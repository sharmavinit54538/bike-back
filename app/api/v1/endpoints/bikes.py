"""
Motorcycle hierarchy and part compatibility verification endpoints.
"""
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.constants import CACHE_TTL_BIKE_HIERARCHY
from app.core.exceptions import NotFoundError
from app.database.redis import cache_get, cache_set
from app.database.session import get_db
from app.models.catalog import (
    BikeBrand,
    BikeModel,
    BikeVariant,
    BikeYear,
    Product,
    ProductCompatibility,
)
from app.models.enums import CompatibilityStatus
from app.schemas.common import ok_response
from app.utils.helpers import try_parse_uuid

router = APIRouter(tags=["Bikes & Compatibility"])


async def resolve_bike_brand(db: AsyncSession, identifier: str) -> BikeBrand:
    uid = try_parse_uuid(identifier)
    stmt = select(BikeBrand).where(BikeBrand.deleted_at.is_(None))
    stmt = stmt.where(BikeBrand.id == uid if uid else BikeBrand.slug == identifier)
    res = await db.execute(stmt)
    obj = res.scalar_one_or_none()
    if obj is None:
        raise NotFoundError(message="Bike brand not found", resource_type="bike_brand")
    return obj


async def resolve_bike_model(db: AsyncSession, identifier: str) -> BikeModel:
    uid = try_parse_uuid(identifier)
    stmt = select(BikeModel).where(BikeModel.deleted_at.is_(None))
    stmt = stmt.where(BikeModel.id == uid if uid else BikeModel.slug == identifier)
    res = await db.execute(stmt)
    obj = res.scalar_one_or_none()
    if obj is None:
        raise NotFoundError(message="Bike model not found", resource_type="bike_model")
    return obj


async def resolve_bike_year(db: AsyncSession, identifier: str) -> BikeYear:
    uid = try_parse_uuid(identifier)
    if not uid:
        raise NotFoundError(message="Bike year not found", resource_type="bike_year")
    res = await db.execute(
        select(BikeYear).where(BikeYear.id == uid, BikeYear.deleted_at.is_(None))
    )
    obj = res.scalar_one_or_none()
    if obj is None:
        raise NotFoundError(message="Bike year not found", resource_type="bike_year")
    return obj


async def resolve_bike_variant(db: AsyncSession, identifier: str) -> BikeVariant:
    uid = try_parse_uuid(identifier)
    stmt = select(BikeVariant).where(BikeVariant.deleted_at.is_(None))
    stmt = stmt.where(BikeVariant.id == uid if uid else BikeVariant.slug == identifier)
    res = await db.execute(stmt)
    obj = res.scalar_one_or_none()
    if obj is None:
        raise NotFoundError(message="Bike variant not found", resource_type="bike_variant")
    return obj


@router.get("/bike-brands")
async def list_bike_brands(
    request: Request,
    include_hierarchy: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
):
    cache_key = f"bike_brands:tree:{include_hierarchy}"
    cached = await cache_get(cache_key)
    if cached is not None:
        return ok_response(data=cached, message="Bike brands retrieved", request=request)

    if include_hierarchy:
        res = await db.execute(
            select(BikeBrand)
            .where(BikeBrand.deleted_at.is_(None), BikeBrand.is_active.is_(True))
            .options(
                selectinload(BikeBrand.models)
                .selectinload(BikeModel.years)
                .selectinload(BikeYear.variants)
            )
            .order_by(BikeBrand.display_order, BikeBrand.name)
        )
        brands = res.scalars().all()
        data = [
            {
                "id": str(b.id),
                "slug": b.slug,
                "name": b.name,
                "logo": b.logo_url,
                "logo_url": b.logo_url,
                "models": [
                    {
                        "id": str(m.id),
                        "slug": m.slug,
                        "brand_id": str(b.id),
                        "name": m.name,
                        "image": m.image_url,
                        "image_url": m.image_url,
                        "years": [
                            {
                                "id": str(y.id),
                                "model_id": str(m.id),
                                "year": y.year,
                                "variants": [
                                    {
                                        "id": str(v.id),
                                        "slug": v.slug,
                                        "year_id": str(y.id),
                                        "name": v.name,
                                        "engine": v.engine,
                                        "cc": v.cc,
                                    }
                                    for v in sorted(y.variants, key=lambda x: (x.display_order, x.name))
                                    if v.deleted_at is None and v.is_active
                                ],
                            }
                            for y in sorted(m.years, key=lambda x: -x.year)
                            if y.deleted_at is None and y.is_active
                        ],
                    }
                    for m in sorted(b.models, key=lambda x: (x.display_order, x.name))
                    if m.deleted_at is None and m.is_active
                ],
            }
            for b in brands
        ]
    else:
        res = await db.execute(
            select(BikeBrand, func.count(BikeModel.id))
            .outerjoin(
                BikeModel,
                (BikeModel.bike_brand_id == BikeBrand.id)
                & (BikeModel.deleted_at.is_(None))
                & (BikeModel.is_active.is_(True)),
            )
            .where(BikeBrand.deleted_at.is_(None), BikeBrand.is_active.is_(True))
            .group_by(BikeBrand.id)
            .order_by(BikeBrand.display_order, BikeBrand.name)
        )
        data = [
            {
                "id": str(b.id),
                "slug": b.slug,
                "name": b.name,
                "logo_url": b.logo_url,
                "models_count": cnt,
            }
            for b, cnt in res.all()
        ]

    await cache_set(cache_key, data, CACHE_TTL_BIKE_HIERARCHY)
    return ok_response(data=data, message="Bike brands retrieved", request=request)


@router.get("/bike-brands/{brand_id}/models")
async def list_models_for_brand(
    brand_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    brand = await resolve_bike_brand(db, brand_id)
    res = await db.execute(
        select(BikeModel, func.count(BikeYear.id))
        .outerjoin(
            BikeYear,
            (BikeYear.bike_model_id == BikeModel.id)
            & (BikeYear.deleted_at.is_(None))
            & (BikeYear.is_active.is_(True)),
        )
        .where(
            BikeModel.bike_brand_id == brand.id,
            BikeModel.deleted_at.is_(None),
            BikeModel.is_active.is_(True),
        )
        .group_by(BikeModel.id)
        .order_by(BikeModel.display_order, BikeModel.name)
    )
    data = [
        {
            "id": str(m.id),
            "slug": m.slug,
            "brand_id": str(m.bike_brand_id),
            "name": m.name,
            "image_url": m.image_url,
            "years_count": cnt,
        }
        for m, cnt in res.all()
    ]
    return ok_response(data=data, message="Models retrieved", request=request)


@router.get("/bike-models/{model_id}/years")
async def list_years_for_model(
    model_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    model = await resolve_bike_model(db, model_id)
    res = await db.execute(
        select(BikeYear, func.count(BikeVariant.id))
        .outerjoin(
            BikeVariant,
            (BikeVariant.bike_year_id == BikeYear.id)
            & (BikeVariant.deleted_at.is_(None))
            & (BikeVariant.is_active.is_(True)),
        )
        .where(
            BikeYear.bike_model_id == model.id,
            BikeYear.deleted_at.is_(None),
            BikeYear.is_active.is_(True),
        )
        .group_by(BikeYear.id)
        .order_by(BikeYear.year.desc())
    )
    data = [
        {
            "id": str(y.id),
            "model_id": str(y.bike_model_id),
            "year": y.year,
            "variants_count": cnt,
        }
        for y, cnt in res.all()
    ]
    return ok_response(data=data, message="Years retrieved", request=request)


@router.get("/bike-years/{year_id}/variants")
async def list_variants_for_year(
    year_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    year_obj = await resolve_bike_year(db, year_id)
    res = await db.execute(
        select(BikeVariant)
        .where(
            BikeVariant.bike_year_id == year_obj.id,
            BikeVariant.deleted_at.is_(None),
            BikeVariant.is_active.is_(True),
        )
        .order_by(BikeVariant.display_order, BikeVariant.name)
    )
    data = [
        {
            "id": str(v.id),
            "slug": v.slug,
            "year_id": str(v.bike_year_id),
            "name": v.name,
            "engine": v.engine,
            "cc": v.cc,
        }
        for v in res.scalars().all()
    ]
    return ok_response(data=data, message="Variants retrieved", request=request)


@router.get("/compatibility/check")
async def check_compatibility(
    request: Request,
    product_id: str = Query(...),
    bike_brand_id: str = Query(...),
    bike_model_id: str = Query(...),
    bike_year: int = Query(...),
    bike_variant_id: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    p_uuid = try_parse_uuid(product_id)
    p_stmt = select(Product).where(Product.deleted_at.is_(None))
    p_stmt = p_stmt.where(Product.id == p_uuid if p_uuid else Product.slug == product_id)
    p_res = await db.execute(p_stmt)
    product = p_res.scalar_one_or_none()
    if product is None:
        raise NotFoundError(message="Product not found", resource_type="product")

    brand = await resolve_bike_brand(db, bike_brand_id)
    model = await resolve_bike_model(db, bike_model_id)
    variant = await resolve_bike_variant(db, bike_variant_id) if bike_variant_id else None

    if product.is_universal_fit:
        return ok_response(
            data={
                "compatible": True,
                "status": CompatibilityStatus.CONFIRMED.value,
                "message": "This is a universal-fit part compatible with your motorcycle",
                "matched_variant": {
                    "brand_id": str(brand.id),
                    "brand_name": brand.name,
                    "model_id": str(model.id),
                    "model_name": model.name,
                    "year": bike_year,
                    "variant": variant.name if variant else None,
                },
            },
            message="Compatibility checked",
            request=request,
        )

    stmt = (
        select(ProductCompatibility)
        .join(BikeYear, ProductCompatibility.bike_year_id == BikeYear.id)
        .options(
            selectinload(ProductCompatibility.bike_brand),
            selectinload(ProductCompatibility.bike_model),
            selectinload(ProductCompatibility.bike_year),
            selectinload(ProductCompatibility.bike_variant),
        )
        .where(
            ProductCompatibility.product_id == product.id,
            ProductCompatibility.bike_brand_id == brand.id,
            ProductCompatibility.bike_model_id == model.id,
        )
    )
    rows = (await db.execute(stmt)).scalars().all()

    exact: Optional[ProductCompatibility] = None
    brand_model_match: Optional[ProductCompatibility] = None

    for row in rows:
        in_year = (row.bike_year.year == bike_year) or (
            row.year_from is not None
            and row.year_to is not None
            and row.year_from <= bike_year <= row.year_to
        )
        if in_year and (
            variant is None
            or row.bike_variant_id is None
            or row.bike_variant_id == variant.id
        ):
            exact = row
            break
        if brand_model_match is None:
            brand_model_match = row

    if exact is not None:
        status_val = exact.compatibility
        compatible = status_val == CompatibilityStatus.CONFIRMED
        msg = (
            "This part is confirmed compatible with your motorcycle"
            if compatible
            else (
                "This part fitment is unverified for your exact variant"
                if status_val == CompatibilityStatus.UNVERIFIED
                else "This part is not compatible with your motorcycle"
            )
        )
        matched = {
            "brand_id": str(exact.bike_brand.id),
            "brand_name": exact.bike_brand.name,
            "model_id": str(exact.bike_model.id),
            "model_name": exact.bike_model.name,
            "year": bike_year,
            "variant": exact.bike_variant.name if exact.bike_variant else (variant.name if variant else None),
        }
    elif brand_model_match is not None:
        status_val = CompatibilityStatus.UNVERIFIED
        compatible = False
        msg = "Fitment for this specific year/variant is unverified; matches the same model"
        matched = {
            "brand_id": str(brand.id),
            "brand_name": brand.name,
            "model_id": str(model.id),
            "model_name": model.name,
            "year": bike_year,
            "variant": variant.name if variant else None,
        }
    else:
        status_val = CompatibilityStatus.INCOMPATIBLE
        compatible = False
        msg = "This part is not confirmed compatible with the selected motorcycle"
        matched = None

    return ok_response(
        data={
            "compatible": compatible,
            "status": status_val.value,
            "message": msg,
            "matched_variant": matched,
        },
        message="Compatibility checked",
        request=request,
    )
