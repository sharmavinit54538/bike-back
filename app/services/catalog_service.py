"""
Catalog serialization, filtering, search, and caching service.
"""
import hashlib
import json
import uuid
from typing import Any, Optional

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.constants import (
    CACHE_TTL_CATEGORY_TREE,
    CACHE_TTL_PRODUCT_LIST,
    CACHE_TTL_SEARCH_SUGGESTIONS,
    SEARCH_MAX_SUGGESTIONS,
)
from app.core.exceptions import NotFoundError
from app.database.redis import cache_get, cache_set
from app.models.catalog import (
    BikeBrand,
    BikeModel,
    BikeVariant,
    BikeYear,
    Brand,
    Category,
    Product,
    ProductCompatibility,
)
from app.models.enums import CompatibilityStatus
from app.schemas.common import PaginationMeta, build_pagination_meta
from app.utils.helpers import try_parse_uuid


def serialize_product_summary(product: Product) -> dict[str, Any]:
    """Serialize product summary matching frontend & API list contract."""
    images = [img.url for img in product.images] if product.images else []
    return {
        "id": str(product.id),
        "sku": product.sku,
        "slug": product.slug,
        "name": product.name,
        "short_description": product.short_description,
        "brand_id": str(product.brand_id),
        "brand_name": product.brand.name if product.brand else "",
        "category_id": str(product.category_id),
        "category_name": product.category.name if product.category else "",
        "images": images,
        "price": float(product.price),
        "original_price": float(product.original_price),
        "discount": float(product.discount_percentage or 0),
        "discount_percentage": float(product.discount_percentage or 0),
        "stock": product.stock_quantity,
        "is_oem": product.is_oem,
        "oem_part_number": product.oem_part_number,
        "rating": float(product.rating or 0),
        "review_count": product.review_count,
        "is_new": product.is_new,
        "is_featured": product.is_featured,
        "is_best_seller": product.is_best_seller,
        "is_universal_fit": product.is_universal_fit,
        "warranty_months": product.warranty_months,
        "tags": product.tags or [],
    }


def serialize_product_detail(
    product: Product, include_cost_price: bool = False
) -> dict[str, Any]:
    """Serialize full product detail with specs and bike compatibilities."""
    data = serialize_product_summary(product)
    data.update(
        {
            "description": product.description,
            "subcategory_id": str(product.subcategory_id) if product.subcategory_id else None,
            "min_stock_level": product.min_stock_level,
            "manufacturer_part_number": product.manufacturer_part_number,
            "barcode": product.barcode,
            "hsn_code": product.hsn_code,
            "tax_rate": float(product.tax_rate),
            "weight_grams": product.weight_grams,
            "dimensions": product.dimensions,
            "return_eligible": product.return_eligible,
            "return_window_days": product.return_window_days,
            "is_genuine_oem": product.is_genuine_oem,
            "is_active": product.is_active,
            "specifications": {
                spec.name: spec.value for spec in (product.specifications or [])
            },
            "compatible_bikes": [
                {
                    "id": str(comp.id),
                    "brand_id": str(comp.bike_brand_id),
                    "brand_name": comp.bike_brand.name if comp.bike_brand else "",
                    "model_id": str(comp.bike_model_id),
                    "model_name": comp.bike_model.name if comp.bike_model else "",
                    "year": comp.bike_year.year if comp.bike_year else None,
                    "variant": comp.bike_variant.name if comp.bike_variant else None,
                    "compatibility": comp.compatibility.value,
                }
                for comp in (product.compatibilities or [])
            ],
            "seo_meta": {
                "title": product.meta_title or product.name,
                "description": product.meta_description or product.short_description,
                "keywords": product.meta_keywords,
            },
            "created_at": product.created_at,
            "updated_at": product.updated_at,
        }
    )
    if include_cost_price:
        data["cost_price"] = float(product.cost_price) if product.cost_price is not None else None
    return data


async def _resolve_ids_or_slugs(
    db: AsyncSession, model_cls: Any, raw_csv: str
) -> list[uuid.UUID]:
    parts = [p.strip() for p in raw_csv.split(",") if p.strip()]
    if not parts:
        return []
    uuids = [try_parse_uuid(p) for p in parts]
    valid_uuids = [u for u in uuids if u is not None]
    slugs = [p for p, u in zip(parts, uuids) if u is None]

    conditions = []
    if valid_uuids:
        conditions.append(model_cls.id.in_(valid_uuids))
    if slugs:
        conditions.append(model_cls.slug.in_(slugs))
    if not conditions:
        return []

    res = await db.execute(
        select(model_cls.id).where(model_cls.deleted_at.is_(None), or_(*conditions))
    )
    return list(res.scalars().all())


async def list_products(
    db: AsyncSession,
    *,
    page: int = 1,
    limit: int = 20,
    search: Optional[str] = None,
    category_id: Optional[str] = None,
    brand_id: Optional[str] = None,
    bike_brand_id: Optional[str] = None,
    bike_model_id: Optional[str] = None,
    bike_year: Optional[int] = None,
    bike_variant_id: Optional[str] = None,
    is_oem: Optional[bool] = None,
    in_stock_only: Optional[bool] = None,
    availability: Optional[str] = None,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    min_rating: Optional[float] = None,
    min_discount: Optional[float] = None,
    min_warranty: Optional[int] = None,
    sort: str = "featured",
    tags: Optional[str] = None,
) -> tuple[list[dict[str, Any]], PaginationMeta]:
    """Query active catalog products with full filtering, sorting, and Redis caching."""
    cache_params = {
        "page": page,
        "limit": limit,
        "search": search,
        "category_id": category_id,
        "brand_id": brand_id,
        "bike_brand_id": bike_brand_id,
        "bike_model_id": bike_model_id,
        "bike_year": bike_year,
        "bike_variant_id": bike_variant_id,
        "is_oem": is_oem,
        "in_stock_only": in_stock_only,
        "availability": availability,
        "min_price": min_price,
        "max_price": max_price,
        "min_rating": min_rating,
        "min_discount": min_discount,
        "min_warranty": min_warranty,
        "sort": sort,
        "tags": tags,
    }
    cache_hash = hashlib.md5(
        json.dumps(cache_params, sort_keys=True, default=str).encode()
    ).hexdigest()
    cache_key = f"products:list:{cache_hash}"
    cached = await cache_get(cache_key)
    if cached is not None:
        return cached["items"], PaginationMeta(**cached["meta"])

    stmt = (
        select(Product)
        .options(
            selectinload(Product.brand),
            selectinload(Product.category),
            selectinload(Product.images),
        )
        .where(Product.deleted_at.is_(None), Product.is_active.is_(True))
    )

    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.join(Brand, Product.brand_id == Brand.id).join(
            Category, Product.category_id == Category.id
        ).where(
            or_(
                Product.name.ilike(term),
                Product.short_description.ilike(term),
                Product.description.ilike(term),
                Product.sku.ilike(term),
                Product.oem_part_number.ilike(term),
                Brand.name.ilike(term),
                Category.name.ilike(term),
            )
        )

    if category_id:
        cat_ids = await _resolve_ids_or_slugs(db, Category, category_id)
        if not cat_ids:
            return [], build_pagination_meta(page, limit, 0)
        # Include direct subcategories
        sub_res = await db.execute(
            select(Category.id).where(Category.parent_id.in_(cat_ids), Category.deleted_at.is_(None))
        )
        all_cat_ids = list(set(cat_ids) | set(sub_res.scalars().all()))
        stmt = stmt.where(
            or_(
                Product.category_id.in_(all_cat_ids),
                Product.subcategory_id.in_(all_cat_ids),
            )
        )

    if brand_id:
        brand_ids = await _resolve_ids_or_slugs(db, Brand, brand_id)
        if not brand_ids:
            return [], build_pagination_meta(page, limit, 0)
        stmt = stmt.where(Product.brand_id.in_(brand_ids))

    if bike_brand_id or bike_model_id or bike_year or bike_variant_id:
        compat_stmt = select(ProductCompatibility.product_id).join(
            BikeYear, ProductCompatibility.bike_year_id == BikeYear.id
        ).where(ProductCompatibility.compatibility != CompatibilityStatus.INCOMPATIBLE)

        if bike_brand_id:
            bb_ids = await _resolve_ids_or_slugs(db, BikeBrand, bike_brand_id)
            if not bb_ids:
                return [], build_pagination_meta(page, limit, 0)
            compat_stmt = compat_stmt.where(ProductCompatibility.bike_brand_id.in_(bb_ids))

        if bike_model_id:
            bm_ids = await _resolve_ids_or_slugs(db, BikeModel, bike_model_id)
            if not bm_ids:
                return [], build_pagination_meta(page, limit, 0)
            compat_stmt = compat_stmt.where(ProductCompatibility.bike_model_id.in_(bm_ids))

        if bike_year:
            compat_stmt = compat_stmt.where(
                or_(
                    BikeYear.year == bike_year,
                    (ProductCompatibility.year_from <= bike_year)
                    & (ProductCompatibility.year_to >= bike_year),
                )
            )

        if bike_variant_id:
            bv_ids = await _resolve_ids_or_slugs(db, BikeVariant, bike_variant_id)
            if bv_ids:
                compat_stmt = compat_stmt.where(
                    or_(
                        ProductCompatibility.bike_variant_id.in_(bv_ids),
                        ProductCompatibility.bike_variant_id.is_(None),
                    )
                )

        stmt = stmt.where(
            or_(Product.id.in_(compat_stmt), Product.is_universal_fit.is_(True))
        )

    if is_oem is not None:
        stmt = stmt.where(Product.is_oem == is_oem)

    if in_stock_only:
        stmt = stmt.where(Product.stock_quantity > 0)

    if availability == "in_stock":
        stmt = stmt.where(Product.stock_quantity > 0)
    elif availability == "low_stock":
        stmt = stmt.where(
            Product.stock_quantity > 0, Product.stock_quantity <= Product.min_stock_level
        )
    elif availability == "out_of_stock":
        stmt = stmt.where(Product.stock_quantity == 0)

    if min_price is not None:
        stmt = stmt.where(Product.price >= min_price)
    if max_price is not None:
        stmt = stmt.where(Product.price <= max_price)
    if min_rating is not None:
        stmt = stmt.where(Product.rating >= min_rating)
    if min_discount is not None:
        stmt = stmt.where(Product.discount_percentage >= min_discount)
    if min_warranty is not None:
        stmt = stmt.where(Product.warranty_months >= min_warranty)

    if tags:
        tag_list = [t.strip() for t in tags.split(",") if t.strip()]
        if tag_list:
            stmt = stmt.where(Product.tags.overlap(tag_list))

    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()

    sort_map = {
        "featured": (Product.is_featured.desc(), Product.rating.desc(), Product.created_at.desc()),
        "price_asc": (Product.price.asc(),),
        "price_desc": (Product.price.desc(),),
        "rating": (Product.rating.desc(), Product.review_count.desc()),
        "newest": (Product.is_new.desc(), Product.created_at.desc()),
        "best_seller": (Product.is_best_seller.desc(), Product.purchase_count.desc()),
    }
    order_cols = sort_map.get(sort, sort_map["featured"])
    res = await db.execute(stmt.order_by(*order_cols).offset((page - 1) * limit).limit(limit))
    items = [serialize_product_summary(p) for p in res.scalars().all()]
    meta = build_pagination_meta(page, limit, total)
    await cache_set(cache_key, {"items": items, "meta": meta.model_dump()}, CACHE_TTL_PRODUCT_LIST)
    return items, meta


async def get_product_detail(
    db: AsyncSession, identifier: str, by_slug_only: bool = False
) -> Product:
    """Resolve active product by UUID or slug with full relationships."""
    uid = None if by_slug_only else try_parse_uuid(identifier)
    stmt = (
        select(Product)
        .options(
            selectinload(Product.brand),
            selectinload(Product.category),
            selectinload(Product.images),
            selectinload(Product.specifications),
            selectinload(Product.compatibilities).selectinload(ProductCompatibility.bike_brand),
            selectinload(Product.compatibilities).selectinload(ProductCompatibility.bike_model),
            selectinload(Product.compatibilities).selectinload(ProductCompatibility.bike_year),
            selectinload(Product.compatibilities).selectinload(ProductCompatibility.bike_variant),
        )
        .where(Product.deleted_at.is_(None), Product.is_active.is_(True))
    )
    stmt = stmt.where(Product.id == uid if uid else Product.slug == identifier)
    res = await db.execute(stmt)
    product = res.scalar_one_or_none()
    if product is None:
        raise NotFoundError(message="Product not found", resource_type="product")
    await db.execute(
        update(Product)
        .where(Product.id == product.id)
        .values(view_count=Product.view_count + 1)
        .execution_options(synchronize_session=False)
    )
    product.view_count = int(product.view_count or 0) + 1
    return product


async def get_search_suggestions(
    db: AsyncSession, query: str, limit: int = SEARCH_MAX_SUGGESTIONS
) -> list[dict[str, Any]]:
    """Autocomplete suggestions across products, bikes, categories, brands, SKUs, OEMs."""
    q = query.strip()
    if not q:
        return []
    cache_key = f"search:suggest:{q.lower()}:{limit}"
    cached = await cache_get(cache_key)
    if cached is not None:
        return cached

    term = f"%{q}%"
    suggestions: list[dict[str, Any]] = []

    prod_res = await db.execute(
        select(Product)
        .options(selectinload(Product.images))
        .where(
            Product.deleted_at.is_(None),
            Product.is_active.is_(True),
            or_(
                Product.name.ilike(term),
                Product.sku.ilike(term),
                Product.oem_part_number.ilike(term),
            ),
        )
        .limit(max(1, limit // 2))
    )
    for p in prod_res.scalars().all():
        img = p.images[0].url if p.images else None
        if p.sku.lower().startswith(q.lower()):
            suggestions.append({"id": str(p.id), "type": "sku", "text": p.sku, "image": img, "count": 1})
        elif p.oem_part_number and q.lower() in p.oem_part_number.lower():
            suggestions.append(
                {"id": str(p.id), "type": "oem", "text": p.oem_part_number, "image": img, "count": 1}
            )
        else:
            suggestions.append({"id": str(p.id), "type": "product", "text": p.name, "image": img, "count": 1})

    cat_res = await db.execute(
        select(Category)
        .where(Category.deleted_at.is_(None), Category.is_active.is_(True), Category.name.ilike(term))
        .limit(3)
    )
    for c in cat_res.scalars().all():
        suggestions.append({"id": str(c.id), "type": "category", "text": c.name, "image": c.image_url})

    brand_res = await db.execute(
        select(Brand)
        .where(Brand.deleted_at.is_(None), Brand.is_active.is_(True), Brand.name.ilike(term))
        .limit(3)
    )
    for b in brand_res.scalars().all():
        suggestions.append({"id": str(b.id), "type": "brand", "text": b.name, "image": b.logo_url})

    bike_res = await db.execute(
        select(BikeModel)
        .options(selectinload(BikeModel.brand))
        .where(BikeModel.deleted_at.is_(None), BikeModel.is_active.is_(True), BikeModel.name.ilike(term))
        .limit(3)
    )
    for bm in bike_res.scalars().all():
        suggestions.append(
            {
                "id": str(bm.id),
                "type": "bike",
                "text": f"{bm.brand.name} {bm.name}",
                "image": bm.image_url,
            }
        )

    result = suggestions[:limit]
    await cache_set(cache_key, result, CACHE_TTL_SEARCH_SUGGESTIONS)
    return result


async def list_categories_tree(
    db: AsyncSession, include_subcategories: bool = True
) -> list[dict[str, Any]]:
    cache_key = f"categories:tree:{include_subcategories}"
    cached = await cache_get(cache_key)
    if cached is not None:
        return cached

    counts_res = await db.execute(
        select(Product.category_id, func.count(Product.id))
        .where(Product.deleted_at.is_(None), Product.is_active.is_(True))
        .group_by(Product.category_id)
    )
    counts = {cid: cnt for cid, cnt in counts_res.all()}

    res = await db.execute(
        select(Category)
        .where(Category.deleted_at.is_(None), Category.is_active.is_(True))
        .order_by(Category.display_order, Category.name)
    )
    all_cats = list(res.scalars().all())
    by_parent: dict[Optional[uuid.UUID], list[Category]] = {}
    for c in all_cats:
        by_parent.setdefault(c.parent_id, []).append(c)

    def _serialize_cat(cat: Category) -> dict[str, Any]:
        children = by_parent.get(cat.id, [])
        item: dict[str, Any] = {
            "id": str(cat.id),
            "name": cat.name,
            "slug": cat.slug,
            "description": cat.description,
            "image_url": cat.image_url,
            "icon": cat.icon,
            "parent_id": str(cat.parent_id) if cat.parent_id else None,
            "product_count": counts.get(cat.id, 0),
            "is_active": cat.is_active,
        }
        if include_subcategories:
            item["subcategories"] = [_serialize_cat(ch) for ch in children]
        return item

    roots = [_serialize_cat(c) for c in by_parent.get(None, [])]
    await cache_set(cache_key, roots, CACHE_TTL_CATEGORY_TREE)
    return roots


async def list_brands(
    db: AsyncSession,
    *,
    is_oem: Optional[bool] = None,
    page: int = 1,
    limit: int = 50,
) -> tuple[list[dict[str, Any]], PaginationMeta]:
    stmt = (
        select(Brand)
        .where(Brand.deleted_at.is_(None), Brand.is_active.is_(True))
    )
    if is_oem is not None:
        stmt = stmt.where(Brand.is_oem == is_oem)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()

    res = await db.execute(
        stmt.order_by(Brand.display_order, Brand.name).offset((page - 1) * limit).limit(limit)
    )
    brands = res.scalars().all()

    counts_res = await db.execute(
        select(Product.brand_id, func.count(Product.id))
        .where(Product.deleted_at.is_(None), Product.is_active.is_(True))
        .group_by(Product.brand_id)
    )
    counts = {bid: cnt for bid, cnt in counts_res.all()}

    data = [
        {
            "id": str(b.id),
            "name": b.name,
            "slug": b.slug,
            "logo_url": b.logo_url,
            "description": b.description,
            "is_oem": b.is_oem,
            "product_count": counts.get(b.id, 0),
            "is_active": b.is_active,
        }
        for b in brands
    ]
    return data, build_pagination_meta(page, limit, total)
