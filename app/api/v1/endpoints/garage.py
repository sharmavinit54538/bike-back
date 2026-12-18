"""
Customer garage endpoints (/api/v1/garage) and compatible parts discovery.
"""
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.endpoints.bikes import (
    resolve_bike_brand,
    resolve_bike_model,
    resolve_bike_variant,
    resolve_bike_year,
)
from app.core.exceptions import NotFoundError, ValidationError
from app.core.permissions import require_customer
from app.database.session import get_db
from app.models.catalog import CustomerBike, Product, ProductCompatibility
from app.models.enums import CompatibilityStatus
from app.models.user import User
from app.schemas.bike import GarageBikeCreate
from app.schemas.common import build_pagination_meta, ok_response
from app.utils.helpers import try_parse_uuid

router = APIRouter(prefix="/garage", tags=["Customer Garage"])


def serialize_customer_bike(cb: CustomerBike) -> dict[str, Any]:
    return {
        "id": str(cb.id),
        "brand_id": str(cb.bike_brand_id),
        "brand_name": cb.bike_brand.name,
        "model_id": str(cb.bike_model_id),
        "model_name": cb.bike_model.name,
        "year_id": str(cb.bike_year_id),
        "year": cb.bike_year.year,
        "variant_id": str(cb.bike_variant_id),
        "variant_name": cb.bike_variant.name,
        "engine": cb.bike_variant.engine,
        "cc": cb.bike_variant.cc,
        "is_primary": cb.is_primary,
        "nickname": cb.nickname,
        "registration_number": cb.registration_number,
        "added_at": cb.created_at,
    }


@router.get("")
async def list_garage_bikes(
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(CustomerBike)
        .options(
            selectinload(CustomerBike.bike_brand),
            selectinload(CustomerBike.bike_model),
            selectinload(CustomerBike.bike_year),
            selectinload(CustomerBike.bike_variant),
        )
        .where(CustomerBike.user_id == current_user.id, CustomerBike.deleted_at.is_(None))
        .order_by(CustomerBike.is_primary.desc(), CustomerBike.created_at.desc())
    )
    bikes = res.scalars().all()
    return ok_response(
        data=[serialize_customer_bike(b) for b in bikes],
        message="Garage retrieved",
        request=request,
    )


@router.post("", status_code=201)
async def add_bike_to_garage(
    payload: GarageBikeCreate,
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    brand = await resolve_bike_brand(db, payload.brand_id)
    model = await resolve_bike_model(db, payload.model_id)
    year_obj = await resolve_bike_year(db, payload.year_id)
    variant = await resolve_bike_variant(db, payload.variant_id)

    if model.bike_brand_id != brand.id:
        raise ValidationError(message="Bike model does not belong to the selected brand")
    if year_obj.bike_model_id != model.id:
        raise ValidationError(message="Bike year does not belong to the selected model")
    if variant.bike_year_id != year_obj.id:
        raise ValidationError(message="Bike variant does not belong to the selected year")

    existing_res = await db.execute(
        select(CustomerBike).where(
            CustomerBike.user_id == current_user.id, CustomerBike.deleted_at.is_(None)
        )
    )
    existing = existing_res.scalars().all()
    make_primary = payload.is_primary or len(existing) == 0

    if make_primary:
        await db.execute(
            update(CustomerBike)
            .where(
                CustomerBike.user_id == current_user.id,
                CustomerBike.deleted_at.is_(None),
                CustomerBike.is_primary.is_(True),
            )
            .values(is_primary=False)
        )

    cb = CustomerBike(
        user_id=current_user.id,
        bike_brand_id=brand.id,
        bike_model_id=model.id,
        bike_year_id=year_obj.id,
        bike_variant_id=variant.id,
        is_primary=make_primary,
        nickname=payload.nickname,
        registration_number=payload.registration_number,
        purchase_date=payload.purchase_date,
    )
    db.add(cb)
    await db.flush()
    cb.bike_brand = brand
    cb.bike_model = model
    cb.bike_year = year_obj
    cb.bike_variant = variant
    return ok_response(
        data=serialize_customer_bike(cb), message="Bike added to garage", request=request
    )


@router.delete("/{bike_id}", status_code=204)
async def remove_bike_from_garage(
    bike_id: str,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(bike_id)
    if not uid:
        raise NotFoundError(message="Saved bike not found", resource_type="customer_bike")
    res = await db.execute(
        select(CustomerBike).where(
            CustomerBike.id == uid,
            CustomerBike.user_id == current_user.id,
            CustomerBike.deleted_at.is_(None),
        )
    )
    cb = res.scalar_one_or_none()
    if cb is None:
        raise NotFoundError(message="Saved bike not found", resource_type="customer_bike")

    was_primary = cb.is_primary
    cb.deleted_at = datetime.now(timezone.utc)
    cb.is_primary = False
    await db.flush()

    if was_primary:
        next_res = await db.execute(
            select(CustomerBike)
            .where(CustomerBike.user_id == current_user.id, CustomerBike.deleted_at.is_(None))
            .order_by(CustomerBike.created_at.desc())
            .limit(1)
        )
        next_bike = next_res.scalar_one_or_none()
        if next_bike:
            next_bike.is_primary = True
            await db.flush()
    return Response(status_code=204)


@router.patch("/{bike_id}/primary")
async def set_primary_bike(
    bike_id: str,
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(bike_id)
    if not uid:
        raise NotFoundError(message="Saved bike not found", resource_type="customer_bike")
    res = await db.execute(
        select(CustomerBike)
        .options(
            selectinload(CustomerBike.bike_brand),
            selectinload(CustomerBike.bike_model),
            selectinload(CustomerBike.bike_year),
            selectinload(CustomerBike.bike_variant),
        )
        .where(
            CustomerBike.id == uid,
            CustomerBike.user_id == current_user.id,
            CustomerBike.deleted_at.is_(None),
        )
    )
    cb = res.scalar_one_or_none()
    if cb is None:
        raise NotFoundError(message="Saved bike not found", resource_type="customer_bike")

    await db.execute(
        update(CustomerBike)
        .where(
            CustomerBike.user_id == current_user.id,
            CustomerBike.deleted_at.is_(None),
            CustomerBike.is_primary.is_(True),
        )
        .values(is_primary=False)
    )
    cb.is_primary = True
    await db.flush()
    return ok_response(
        data=serialize_customer_bike(cb), message="Primary bike updated", request=request
    )


@router.get("/compatible-parts")
async def get_compatible_parts_for_primary_bike(
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    category_id: Optional[str] = Query(default=None),
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    from app.services.catalog_service import serialize_product_summary

    bike_res = await db.execute(
        select(CustomerBike)
        .where(
            CustomerBike.user_id == current_user.id,
            CustomerBike.deleted_at.is_(None),
            CustomerBike.is_primary.is_(True),
        )
        .limit(1)
    )
    primary = bike_res.scalar_one_or_none()
    if primary is None:
        meta = build_pagination_meta(page, limit, 0)
        return ok_response(
            data=[],
            message="No primary bike saved in garage",
            meta=meta,
            request=request,
        )

    compat_subq = select(ProductCompatibility.product_id).where(
        ProductCompatibility.bike_brand_id == primary.bike_brand_id,
        ProductCompatibility.bike_model_id == primary.bike_model_id,
        ProductCompatibility.compatibility == CompatibilityStatus.CONFIRMED,
    )
    stmt = (
        select(Product)
        .options(
            selectinload(Product.brand),
            selectinload(Product.category),
            selectinload(Product.images),
        )
        .where(
            Product.deleted_at.is_(None),
            Product.is_active.is_(True),
            or_(Product.id.in_(compat_subq), Product.is_universal_fit.is_(True)),
        )
    )
    if category_id:
        cat_uuid = try_parse_uuid(category_id)
        if cat_uuid:
            stmt = stmt.where(Product.category_id == cat_uuid)

    total = (
        await db.execute(select(func.count()).select_from(stmt.subquery()))
    ).scalar_one()

    res = await db.execute(
        stmt.order_by(Product.is_featured.desc(), Product.rating.desc())
        .offset((page - 1) * limit)
        .limit(limit)
    )
    products = [serialize_product_summary(p) for p in res.scalars().all()]
    return ok_response(
        data=products,
        message="Compatible parts retrieved",
        meta=build_pagination_meta(page, limit, total),
        request=request,
    )
