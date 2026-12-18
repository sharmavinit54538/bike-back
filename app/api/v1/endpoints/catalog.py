"""
Public Product, Category, Brand, and Search Autocomplete endpoints.
"""
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import NotFoundError
from app.database.session import get_db
from app.models.catalog import Brand, Category, Product
from app.schemas.common import ok_response
from app.services import catalog_service
from app.utils.helpers import try_parse_uuid

router = APIRouter(tags=["Product Catalog"])


@router.get("/products")
async def list_products(
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    search: Optional[str] = Query(default=None),
    category_id: Optional[str] = Query(default=None),
    brand_id: Optional[str] = Query(default=None),
    bike_brand_id: Optional[str] = Query(default=None),
    bike_model_id: Optional[str] = Query(default=None),
    bike_year: Optional[int] = Query(default=None),
    bike_variant_id: Optional[str] = Query(default=None),
    is_oem: Optional[bool] = Query(default=None),
    in_stock_only: Optional[bool] = Query(default=None),
    availability: Optional[str] = Query(default=None),
    min_price: Optional[float] = Query(default=None, ge=0),
    max_price: Optional[float] = Query(default=None, ge=0),
    min_rating: Optional[float] = Query(default=None, ge=0, le=5),
    min_discount: Optional[float] = Query(default=None, ge=0, le=100),
    min_warranty: Optional[int] = Query(default=None, ge=0),
    sort: str = Query(default="featured"),
    tags: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    items, meta = await catalog_service.list_products(
        db,
        page=page,
        limit=limit,
        search=search,
        category_id=category_id,
        brand_id=brand_id,
        bike_brand_id=bike_brand_id,
        bike_model_id=bike_model_id,
        bike_year=bike_year,
        bike_variant_id=bike_variant_id,
        is_oem=is_oem,
        in_stock_only=in_stock_only,
        availability=availability,
        min_price=min_price,
        max_price=max_price,
        min_rating=min_rating,
        min_discount=min_discount,
        min_warranty=min_warranty,
        sort=sort,
        tags=tags,
    )
    return ok_response(data=items, message="Products retrieved", meta=meta, request=request)


@router.get("/products/featured")
async def get_featured_products(
    request: Request,
    limit: int = Query(default=10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Product)
        .options(selectinload(Product.brand), selectinload(Product.category), selectinload(Product.images))
        .where(
            Product.deleted_at.is_(None),
            Product.is_active.is_(True),
            Product.is_featured.is_(True),
        )
        .order_by(Product.rating.desc(), Product.created_at.desc())
        .limit(limit)
    )
    return ok_response(
        data=[catalog_service.serialize_product_summary(p) for p in res.scalars().all()],
        message="Featured products retrieved",
        request=request,
    )


@router.get("/products/best-sellers")
async def get_best_sellers(
    request: Request,
    limit: int = Query(default=10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Product)
        .options(selectinload(Product.brand), selectinload(Product.category), selectinload(Product.images))
        .where(
            Product.deleted_at.is_(None),
            Product.is_active.is_(True),
            Product.is_best_seller.is_(True),
        )
        .order_by(Product.purchase_count.desc(), Product.review_count.desc())
        .limit(limit)
    )
    return ok_response(
        data=[catalog_service.serialize_product_summary(p) for p in res.scalars().all()],
        message="Best sellers retrieved",
        request=request,
    )


@router.get("/products/new-arrivals")
async def get_new_arrivals(
    request: Request,
    limit: int = Query(default=10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Product)
        .options(selectinload(Product.brand), selectinload(Product.category), selectinload(Product.images))
        .where(Product.deleted_at.is_(None), Product.is_active.is_(True))
        .order_by(Product.is_new.desc(), Product.created_at.desc())
        .limit(limit)
    )
    return ok_response(
        data=[catalog_service.serialize_product_summary(p) for p in res.scalars().all()],
        message="New arrivals retrieved",
        request=request,
    )


@router.get("/products/slug/{slug}")
async def get_product_by_slug(
    slug: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    prod = await catalog_service.get_product_detail(db, slug, by_slug_only=True)
    return ok_response(
        data=catalog_service.serialize_product_detail(prod),
        message="Product retrieved",
        request=request,
    )


async def _get_related_impl(db: AsyncSession, product_id: str, limit: int):
    prod = await catalog_service.get_product_detail(db, product_id)
    res = await db.execute(
        select(Product)
        .options(selectinload(Product.brand), selectinload(Product.category), selectinload(Product.images))
        .where(
            Product.deleted_at.is_(None),
            Product.is_active.is_(True),
            Product.category_id == prod.category_id,
            Product.id != prod.id,
        )
        .order_by(Product.rating.desc())
        .limit(limit)
    )
    return [catalog_service.serialize_product_summary(p) for p in res.scalars().all()]


@router.get("/products/related/{product_id}")
async def get_related_products_alt(
    product_id: str,
    request: Request,
    limit: int = Query(default=4, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
):
    data = await _get_related_impl(db, product_id, limit)
    return ok_response(data=data, message="Related products retrieved", request=request)


@router.get("/products/{product_id}/related")
async def get_related_products(
    product_id: str,
    request: Request,
    limit: int = Query(default=4, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
):
    data = await _get_related_impl(db, product_id, limit)
    return ok_response(data=data, message="Related products retrieved", request=request)


@router.get("/products/{product_id}")
async def get_product(
    product_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    prod = await catalog_service.get_product_detail(db, product_id)
    return ok_response(
        data=catalog_service.serialize_product_detail(prod),
        message="Product retrieved",
        request=request,
    )


@router.get("/search/suggestions")
async def search_suggestions(
    request: Request,
    q: str = Query(default="", min_length=1),
    limit: int = Query(default=10, ge=1, le=30),
    db: AsyncSession = Depends(get_db),
):
    data = await catalog_service.get_search_suggestions(db, q, limit)
    return ok_response(data=data, message="Suggestions retrieved", request=request)


@router.get("/categories")
async def list_categories(
    request: Request,
    include_subcategories: bool = Query(default=True),
    db: AsyncSession = Depends(get_db),
):
    data = await catalog_service.list_categories_tree(db, include_subcategories=include_subcategories)
    return ok_response(data=data, message="Categories retrieved", request=request)


async def _resolve_category(db: AsyncSession, identifier: str) -> Category:
    uid = try_parse_uuid(identifier)
    stmt = select(Category).where(Category.deleted_at.is_(None), Category.is_active.is_(True))
    stmt = stmt.where(Category.id == uid if uid else Category.slug == identifier)
    cat = (await db.execute(stmt)).scalar_one_or_none()
    if cat is None:
        raise NotFoundError(message="Category not found", resource_type="category")
    return cat


@router.get("/categories/{category_id}")
async def get_category(
    category_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    cat = await _resolve_category(db, category_id)
    cnt = (
        await db.execute(
            select(func.count(Product.id)).where(
                Product.category_id == cat.id,
                Product.deleted_at.is_(None),
                Product.is_active.is_(True),
            )
        )
    ).scalar_one()
    return ok_response(
        data={
            "id": str(cat.id),
            "name": cat.name,
            "slug": cat.slug,
            "description": cat.description,
            "image_url": cat.image_url,
            "icon": cat.icon,
            "parent_id": str(cat.parent_id) if cat.parent_id else None,
            "product_count": cnt,
            "is_active": cat.is_active,
        },
        message="Category retrieved",
        request=request,
    )


@router.get("/categories/{category_id}/products")
async def get_category_products(
    category_id: str,
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    sort: str = Query(default="featured"),
    db: AsyncSession = Depends(get_db),
):
    cat = await _resolve_category(db, category_id)
    items, meta = await catalog_service.list_products(
        db, page=page, limit=limit, category_id=str(cat.id), sort=sort
    )
    return ok_response(data=items, message="Category products retrieved", meta=meta, request=request)


@router.get("/brands")
async def list_brands(
    request: Request,
    is_oem: Optional[bool] = Query(default=None),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    data, meta = await catalog_service.list_brands(db, is_oem=is_oem, page=page, limit=limit)
    return ok_response(data=data, message="Brands retrieved", meta=meta, request=request)


async def _resolve_brand(db: AsyncSession, identifier: str) -> Brand:
    uid = try_parse_uuid(identifier)
    stmt = select(Brand).where(Brand.deleted_at.is_(None), Brand.is_active.is_(True))
    stmt = stmt.where(Brand.id == uid if uid else Brand.slug == identifier)
    brand = (await db.execute(stmt)).scalar_one_or_none()
    if brand is None:
        raise NotFoundError(message="Brand not found", resource_type="brand")
    return brand


@router.get("/brands/{brand_id}")
async def get_brand(
    brand_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    b = await _resolve_brand(db, brand_id)
    cnt = (
        await db.execute(
            select(func.count(Product.id)).where(
                Product.brand_id == b.id,
                Product.deleted_at.is_(None),
                Product.is_active.is_(True),
            )
        )
    ).scalar_one()
    return ok_response(
        data={
            "id": str(b.id),
            "name": b.name,
            "slug": b.slug,
            "logo_url": b.logo_url,
            "description": b.description,
            "is_oem": b.is_oem,
            "product_count": cnt,
            "is_active": b.is_active,
        },
        message="Brand retrieved",
        request=request,
    )


@router.get("/brands/{brand_id}/products")
async def get_brand_products(
    brand_id: str,
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    sort: str = Query(default="featured"),
    db: AsyncSession = Depends(get_db),
):
    b = await _resolve_brand(db, brand_id)
    items, meta = await catalog_service.list_products(
        db, page=page, limit=limit, brand_id=str(b.id), sort=sort
    )
    return ok_response(data=items, message="Brand products retrieved", meta=meta, request=request)
