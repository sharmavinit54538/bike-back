"""
Admin catalog, bike hierarchy, compatibility, and inventory endpoints (/api/v1/admin).
"""
import csv
import io
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.permissions import require_admin
from app.database.redis import cache_delete_pattern
from app.database.session import get_db
from app.models.catalog import (
    BikeBrand,
    BikeModel,
    BikeVariant,
    BikeYear,
    Brand,
    Category,
    Product,
    ProductCompatibility,
    ProductImage,
    ProductSpecification,
)
from app.models.inventory import Inventory, InventoryTransaction
from app.models.user import User
from app.schemas.admin import (
    AdminBikeBrandCreate,
    AdminBikeModelCreate,
    AdminBikeVariantCreate,
    AdminBikeYearCreate,
    AdminBrandCreate,
    AdminBrandUpdate,
    AdminCategoryCreate,
    AdminCategoryUpdate,
    AdminCompatibilityBulkCreate,
    AdminCompatibilityCreate,
    AdminProductCreate,
    AdminProductUpdate,
    InventoryAdjustRequest,
)
from app.schemas.common import build_pagination_meta, ok_response
from app.services.audit_service import record_audit_log
from app.services.catalog_service import serialize_product_detail
from app.services.inventory_service import adjust_inventory_admin
from app.utils.helpers import make_slug, try_parse_uuid

router = APIRouter(prefix="/admin", tags=["Admin - Catalog & Inventory"])


# -----------------------------------------------------------------------------
# Products CRUD + Bulk Import / Export
# -----------------------------------------------------------------------------
@router.get("/products")
async def admin_list_products(
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    search: Optional[str] = Query(default=None),
    is_active: Optional[bool] = Query(default=None),
    category_id: Optional[str] = Query(default=None),
    brand_id: Optional[str] = Query(default=None),
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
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
        .where(Product.deleted_at.is_(None))
    )
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(or_(Product.name.ilike(term), Product.sku.ilike(term)))
    if is_active is not None:
        stmt = stmt.where(Product.is_active == is_active)
    if category_id:
        cid = try_parse_uuid(category_id)
        if cid:
            stmt = stmt.where(Product.category_id == cid)
    if brand_id:
        bid = try_parse_uuid(brand_id)
        if bid:
            stmt = stmt.where(Product.brand_id == bid)

    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    res = await db.execute(
        stmt.order_by(Product.created_at.desc()).offset((page - 1) * limit).limit(limit)
    )
    items = [serialize_product_detail(p, include_cost_price=True) for p in res.scalars().all()]
    return ok_response(
        data=items,
        message="Admin products retrieved",
        meta=build_pagination_meta(page, limit, total),
        request=request,
    )


@router.get("/products/export")
async def admin_export_products_csv(
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Product)
        .options(selectinload(Product.brand), selectinload(Product.category))
        .where(Product.deleted_at.is_(None))
        .order_by(Product.sku)
    )
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["sku", "name", "brand", "category", "price", "original_price", "stock", "is_oem", "is_active"])
    for p in res.scalars().all():
        writer.writerow([
            p.sku,
            p.name,
            p.brand.name if p.brand else "",
            p.category.name if p.category else "",
            float(p.price),
            float(p.original_price),
            p.stock_quantity,
            p.is_oem,
            p.is_active,
        ])
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="motoparts-products.csv"'},
    )


@router.post("/products/bulk-import")
async def admin_bulk_import_products(
    request: Request,
    file: UploadFile = File(...),
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    content = (await file.read()).decode("utf-8", errors="ignore")
    reader = csv.DictReader(io.StringIO(content))
    created_count = 0
    errors: list[str] = []

    for idx, row in enumerate(reader, start=2):
        try:
            sku = (row.get("sku") or "").strip()
            name = (row.get("name") or "").strip()
            brand_id = try_parse_uuid((row.get("brand_id") or "").strip())
            cat_id = try_parse_uuid((row.get("category_id") or "").strip())
            if not sku or not name or not brand_id or not cat_id:
                errors.append(f"Row {idx}: missing sku, name, brand_id, or category_id")
                continue
            price = Decimal(row.get("price") or "0")
            orig = Decimal(row.get("original_price") or str(price))
            stock = int(row.get("stock_quantity") or row.get("stock") or "0")
            prod = Product(
                sku=sku,
                name=name,
                slug=make_slug(f"{name}-{sku}"),
                brand_id=brand_id,
                category_id=cat_id,
                price=price,
                original_price=orig,
                stock_quantity=stock,
            )
            db.add(prod)
            await db.flush()
            db.add(Inventory(product_id=prod.id, available_quantity=stock))
            created_count += 1
        except Exception as exc:
            errors.append(f"Row {idx}: {exc}")

    await cache_delete_pattern("products:*")
    await record_audit_log(
        db,
        action="bulk_import_products",
        resource_type="product",
        user_id=current_user.id,
        new_values={"created": created_count, "errors": len(errors)},
        request=request,
    )
    return ok_response(
        data={"created": created_count, "errors": errors},
        message=f"Imported {created_count} products",
        request=request,
    )


@router.post("/products", status_code=201)
async def admin_create_product(
    payload: AdminProductCreate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    brand_uuid = try_parse_uuid(payload.brand_id)
    cat_uuid = try_parse_uuid(payload.category_id)
    if not brand_uuid or not cat_uuid:
        raise ValidationError(message="Valid brand_id and category_id UUIDs are required")

    dup = (
        await db.execute(select(Product).where(Product.sku == payload.sku, Product.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if dup is not None:
        raise ConflictError(message=f"Product with SKU '{payload.sku}' already exists")

    slug = payload.slug or make_slug(f"{payload.name}-{payload.sku}")
    prod = Product(
        sku=payload.sku.strip(),
        name=payload.name.strip(),
        slug=slug,
        short_description=payload.short_description,
        description=payload.description,
        brand_id=brand_uuid,
        category_id=cat_uuid,
        subcategory_id=try_parse_uuid(payload.subcategory_id) if payload.subcategory_id else None,
        is_oem=payload.is_oem,
        is_genuine_oem=payload.is_genuine_oem,
        is_universal_fit=payload.is_universal_fit,
        oem_part_number=payload.oem_part_number,
        manufacturer_part_number=payload.manufacturer_part_number,
        barcode=payload.barcode,
        hsn_code=payload.hsn_code,
        tax_rate=payload.tax_rate,
        price=payload.price,
        original_price=max(payload.original_price, payload.price),
        cost_price=payload.cost_price,
        stock_quantity=payload.stock_quantity,
        min_stock_level=payload.min_stock_level,
        warranty_months=payload.warranty_months,
        return_eligible=payload.return_eligible,
        return_window_days=payload.return_window_days,
        is_active=payload.is_active,
        is_featured=payload.is_featured,
        is_best_seller=payload.is_best_seller,
        is_new=payload.is_new,
        tags=payload.tags or None,
    )
    db.add(prod)
    await db.flush()

    for idx, url in enumerate(payload.images):
        db.add(
            ProductImage(
                product_id=prod.id,
                url=url,
                display_order=idx,
                is_primary=(idx == 0),
            )
        )
    for idx, (k, v) in enumerate(payload.specifications.items()):
        db.add(ProductSpecification(product_id=prod.id, name=k, value=v, display_order=idx))

    db.add(
        Inventory(
            product_id=prod.id,
            available_quantity=payload.stock_quantity,
            reorder_point=max(payload.min_stock_level * 2, 10),
        )
    )
    await db.flush()
    await cache_delete_pattern("products:*")
    await record_audit_log(
        db,
        action="create",
        resource_type="product",
        user_id=current_user.id,
        resource_id=prod.id,
        new_values={"sku": prod.sku, "name": prod.name, "price": float(prod.price)},
        request=request,
    )
    loaded = (
        await db.execute(
            select(Product)
            .execution_options(populate_existing=True)
            .options(
                selectinload(Product.brand),
                selectinload(Product.category),
                selectinload(Product.images),
                selectinload(Product.specifications),
                selectinload(Product.compatibilities),
            )
            .where(Product.id == prod.id)
        )
    ).scalar_one()
    return ok_response(
        data=serialize_product_detail(loaded, include_cost_price=True),
        message="Product created",
        request=request,
    )


@router.get("/products/{product_id}")
async def admin_get_product(
    product_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(product_id)
    if not uid:
        raise NotFoundError(message="Product not found", resource_type="product")
    prod = (
        await db.execute(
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
            .where(Product.id == uid, Product.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if prod is None:
        raise NotFoundError(message="Product not found", resource_type="product")
    return ok_response(
        data=serialize_product_detail(prod, include_cost_price=True),
        message="Product retrieved",
        request=request,
    )


@router.patch("/products/{product_id}")
async def admin_update_product(
    product_id: str,
    payload: AdminProductUpdate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(product_id)
    if not uid:
        raise NotFoundError(message="Product not found", resource_type="product")
    prod = (
        await db.execute(
            select(Product)
            .options(selectinload(Product.images), selectinload(Product.specifications))
            .where(Product.id == uid, Product.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if prod is None:
        raise NotFoundError(message="Product not found", resource_type="product")

    old_price = float(prod.price)
    updates = payload.model_dump(exclude_unset=True)
    images = updates.pop("images", None)
    specs = updates.pop("specifications", None)

    for k, v in updates.items():
        if k in {"brand_id", "category_id", "subcategory_id"} and v is not None:
            v = try_parse_uuid(v)
        setattr(prod, k, v)

    if "stock_quantity" in updates:
        inv = (
            await db.execute(
                select(Inventory).where(
                    Inventory.product_id == prod.id, Inventory.warehouse_id.is_(None)
                )
            )
        ).scalar_one_or_none()
        if inv is not None:
            inv.available_quantity = prod.stock_quantity

    if images is not None:
        for img in list(prod.images):
            await db.delete(img)
        await db.flush()
        for idx, url in enumerate(images):
            db.add(ProductImage(product_id=prod.id, url=url, display_order=idx, is_primary=(idx == 0)))

    if specs is not None:
        for s in list(prod.specifications):
            await db.delete(s)
        await db.flush()
        for idx, (k, v) in enumerate(specs.items()):
            db.add(ProductSpecification(product_id=prod.id, name=k, value=v, display_order=idx))

    await db.flush()
    await cache_delete_pattern("products:*")
    await record_audit_log(
        db,
        action="update",
        resource_type="product",
        user_id=current_user.id,
        resource_id=prod.id,
        old_values={"price": old_price},
        new_values={"price": float(prod.price)},
        request=request,
    )
    loaded = (
        await db.execute(
            select(Product)
            .execution_options(populate_existing=True)
            .options(
                selectinload(Product.brand),
                selectinload(Product.category),
                selectinload(Product.images),
                selectinload(Product.specifications),
                selectinload(Product.compatibilities),
            )
            .where(Product.id == prod.id)
        )
    ).scalar_one()
    return ok_response(
        data=serialize_product_detail(loaded, include_cost_price=True),
        message="Product updated",
        request=request,
    )


@router.delete("/products/{product_id}")
async def admin_deactivate_product(
    product_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(product_id)
    if not uid:
        raise NotFoundError(message="Product not found", resource_type="product")
    prod = (
        await db.execute(select(Product).where(Product.id == uid, Product.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if prod is None:
        raise NotFoundError(message="Product not found", resource_type="product")
    prod.is_active = False
    prod.deleted_at = datetime.now(timezone.utc)
    await db.flush()
    await cache_delete_pattern("products:*")
    await record_audit_log(
        db,
        action="delete",
        resource_type="product",
        user_id=current_user.id,
        resource_id=prod.id,
        request=request,
    )
    return ok_response(message="Product deactivated", request=request)


# -----------------------------------------------------------------------------
# Categories & Brands CRUD
# -----------------------------------------------------------------------------
@router.get("/categories")
async def admin_list_categories(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Category).where(Category.deleted_at.is_(None)).order_by(Category.display_order, Category.name)
    )
    data = [
        {
            "id": str(c.id),
            "name": c.name,
            "slug": c.slug,
            "description": c.description,
            "image_url": c.image_url,
            "icon": c.icon,
            "parent_id": str(c.parent_id) if c.parent_id else None,
            "display_order": c.display_order,
            "is_active": c.is_active,
        }
        for c in res.scalars().all()
    ]
    return ok_response(data=data, message="Categories retrieved", request=request)


@router.post("/categories", status_code=201)
async def admin_create_category(
    payload: AdminCategoryCreate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    cat = Category(
        name=payload.name.strip(),
        slug=payload.slug or make_slug(payload.name),
        description=payload.description,
        image_url=payload.image_url,
        icon=payload.icon,
        parent_id=try_parse_uuid(payload.parent_id) if payload.parent_id else None,
        display_order=payload.display_order,
        is_active=payload.is_active,
    )
    db.add(cat)
    await db.flush()
    await cache_delete_pattern("categories:*")
    return ok_response(
        data={"id": str(cat.id), "name": cat.name, "slug": cat.slug, "is_active": cat.is_active},
        message="Category created",
        request=request,
    )


@router.get("/categories/{cat_id}")
async def admin_get_category(
    cat_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(cat_id)
    cat = (
        await db.execute(select(Category).where(Category.id == uid, Category.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if cat is None:
        raise NotFoundError(message="Category not found")
    return ok_response(
        data={
            "id": str(cat.id),
            "name": cat.name,
            "slug": cat.slug,
            "description": cat.description,
            "image_url": cat.image_url,
            "icon": cat.icon,
            "is_active": cat.is_active,
        },
        message="Category retrieved",
        request=request,
    )


@router.patch("/categories/{cat_id}")
async def admin_update_category(
    cat_id: str,
    payload: AdminCategoryUpdate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(cat_id)
    cat = (
        await db.execute(select(Category).where(Category.id == uid, Category.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if cat is None:
        raise NotFoundError(message="Category not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        if k == "parent_id" and v is not None:
            v = try_parse_uuid(v)
        setattr(cat, k, v)
    await db.flush()
    await cache_delete_pattern("categories:*")
    return ok_response(
        data={"id": str(cat.id), "name": cat.name, "slug": cat.slug, "is_active": cat.is_active},
        message="Category updated",
        request=request,
    )


@router.delete("/categories/{cat_id}")
async def admin_delete_category(
    cat_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(cat_id)
    cat = (
        await db.execute(select(Category).where(Category.id == uid, Category.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if cat is None:
        raise NotFoundError(message="Category not found")
    cat.is_active = False
    cat.deleted_at = datetime.now(timezone.utc)
    await db.flush()
    await cache_delete_pattern("categories:*")
    return ok_response(message="Category deactivated", request=request)


@router.get("/brands")
async def admin_list_brands(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Brand).where(Brand.deleted_at.is_(None)).order_by(Brand.display_order, Brand.name)
    )
    data = [
        {
            "id": str(b.id),
            "name": b.name,
            "slug": b.slug,
            "logo_url": b.logo_url,
            "description": b.description,
            "is_oem": b.is_oem,
            "is_active": b.is_active,
        }
        for b in res.scalars().all()
    ]
    return ok_response(data=data, message="Brands retrieved", request=request)


@router.post("/brands", status_code=201)
async def admin_create_brand(
    payload: AdminBrandCreate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    brand = Brand(
        name=payload.name.strip(),
        slug=payload.slug or make_slug(payload.name),
        logo_url=payload.logo_url,
        description=payload.description,
        is_oem=payload.is_oem,
        website_url=payload.website_url,
        country_of_origin=payload.country_of_origin,
        display_order=payload.display_order,
        is_active=payload.is_active,
    )
    db.add(brand)
    await db.flush()
    return ok_response(
        data={"id": str(brand.id), "name": brand.name, "slug": brand.slug, "is_oem": brand.is_oem},
        message="Brand created",
        request=request,
    )


@router.get("/brands/{brand_id}")
async def admin_get_brand(
    brand_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(brand_id)
    b = (
        await db.execute(select(Brand).where(Brand.id == uid, Brand.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if b is None:
        raise NotFoundError(message="Brand not found")
    return ok_response(
        data={"id": str(b.id), "name": b.name, "slug": b.slug, "is_oem": b.is_oem, "is_active": b.is_active},
        message="Brand retrieved",
        request=request,
    )


@router.patch("/brands/{brand_id}")
async def admin_update_brand(
    brand_id: str,
    payload: AdminBrandUpdate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(brand_id)
    b = (
        await db.execute(select(Brand).where(Brand.id == uid, Brand.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if b is None:
        raise NotFoundError(message="Brand not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(b, k, v)
    await db.flush()
    return ok_response(
        data={"id": str(b.id), "name": b.name, "slug": b.slug, "is_active": b.is_active},
        message="Brand updated",
        request=request,
    )


@router.delete("/brands/{brand_id}")
async def admin_delete_brand(
    brand_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(brand_id)
    b = (
        await db.execute(select(Brand).where(Brand.id == uid, Brand.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if b is None:
        raise NotFoundError(message="Brand not found")
    b.is_active = False
    b.deleted_at = datetime.now(timezone.utc)
    await db.flush()
    return ok_response(message="Brand deactivated", request=request)


# -----------------------------------------------------------------------------
# Bike Hierarchy CRUD
# -----------------------------------------------------------------------------
@router.get("/bike-brands")
async def admin_list_bike_brands(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(BikeBrand).where(BikeBrand.deleted_at.is_(None)).order_by(BikeBrand.name)
    )
    return ok_response(
        data=[{"id": str(b.id), "name": b.name, "slug": b.slug, "is_active": b.is_active} for b in res.scalars().all()],
        message="Bike brands retrieved",
        request=request,
    )


@router.post("/bike-brands", status_code=201)
async def admin_create_bike_brand(
    payload: AdminBikeBrandCreate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    bb = BikeBrand(
        name=payload.name.strip(),
        slug=payload.slug or make_slug(payload.name),
        logo_url=payload.logo_url,
        description=payload.description,
        country_of_origin=payload.country_of_origin,
        is_active=payload.is_active,
    )
    db.add(bb)
    await db.flush()
    await cache_delete_pattern("bike_brands:*")
    return ok_response(data={"id": str(bb.id), "name": bb.name, "slug": bb.slug}, message="Bike brand created", request=request)


@router.get("/bike-brands/{brand_id}")
@router.patch("/bike-brands/{brand_id}")
async def admin_bike_brand_detail_or_update(
    brand_id: str,
    request: Request,
    payload: Optional[AdminBikeBrandCreate] = None,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(brand_id)
    bb = (await db.execute(select(BikeBrand).where(BikeBrand.id == uid, BikeBrand.deleted_at.is_(None)))).scalar_one_or_none()
    if bb is None:
        raise NotFoundError(message="Bike brand not found")
    if request.method == "PATCH" and payload is not None:
        bb.name = payload.name.strip()
        bb.logo_url = payload.logo_url
        bb.is_active = payload.is_active
        await db.flush()
        await cache_delete_pattern("bike_brands:*")
    return ok_response(data={"id": str(bb.id), "name": bb.name, "slug": bb.slug, "is_active": bb.is_active}, message="Bike brand", request=request)


@router.delete("/bike-brands/{brand_id}")
async def admin_delete_bike_brand(
    brand_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(brand_id)
    bb = (await db.execute(select(BikeBrand).where(BikeBrand.id == uid, BikeBrand.deleted_at.is_(None)))).scalar_one_or_none()
    if bb is None:
        raise NotFoundError(message="Bike brand not found")
    bb.is_active = False
    bb.deleted_at = datetime.now(timezone.utc)
    await db.flush()
    await cache_delete_pattern("bike_brands:*")
    return ok_response(message="Bike brand deactivated", request=request)


@router.get("/bike-brands/{brand_id}/models")
async def admin_list_bike_models(
    brand_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(brand_id)
    res = await db.execute(
        select(BikeModel).where(BikeModel.bike_brand_id == uid, BikeModel.deleted_at.is_(None))
    )
    return ok_response(
        data=[{"id": str(m.id), "name": m.name, "slug": m.slug, "is_active": m.is_active} for m in res.scalars().all()],
        message="Bike models retrieved",
        request=request,
    )


@router.post("/bike-brands/{brand_id}/models", status_code=201)
async def admin_create_bike_model(
    brand_id: str,
    payload: AdminBikeModelCreate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(brand_id)
    if not uid:
        raise NotFoundError(message="Bike brand not found")
    bm = BikeModel(
        bike_brand_id=uid,
        name=payload.name.strip(),
        slug=payload.slug or make_slug(payload.name),
        image_url=payload.image_url,
        description=payload.description,
        launch_year=payload.launch_year,
        is_active=payload.is_active,
    )
    db.add(bm)
    await db.flush()
    await cache_delete_pattern("bike_brands:*")
    return ok_response(data={"id": str(bm.id), "name": bm.name, "slug": bm.slug}, message="Bike model created", request=request)


@router.get("/bike-models/{model_id}")
@router.patch("/bike-models/{model_id}")
@router.delete("/bike-models/{model_id}")
async def admin_bike_model_ops(
    model_id: str,
    request: Request,
    payload: Optional[AdminBikeModelCreate] = None,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(model_id)
    bm = (await db.execute(select(BikeModel).where(BikeModel.id == uid, BikeModel.deleted_at.is_(None)))).scalar_one_or_none()
    if bm is None:
        raise NotFoundError(message="Bike model not found")
    if request.method == "DELETE":
        bm.is_active = False
        bm.deleted_at = datetime.now(timezone.utc)
        await db.flush()
        await cache_delete_pattern("bike_brands:*")
        return ok_response(message="Bike model deactivated", request=request)
    if request.method == "PATCH" and payload is not None:
        bm.name = payload.name.strip()
        bm.image_url = payload.image_url
        bm.is_active = payload.is_active
        await db.flush()
        await cache_delete_pattern("bike_brands:*")
    return ok_response(data={"id": str(bm.id), "name": bm.name, "slug": bm.slug}, message="Bike model", request=request)


@router.get("/bike-models/{model_id}/years")
async def admin_list_bike_years(
    model_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(model_id)
    res = await db.execute(
        select(BikeYear).where(BikeYear.bike_model_id == uid, BikeYear.deleted_at.is_(None))
    )
    return ok_response(
        data=[{"id": str(y.id), "year": y.year, "is_active": y.is_active} for y in res.scalars().all()],
        message="Bike years retrieved",
        request=request,
    )


@router.post("/bike-models/{model_id}/years", status_code=201)
async def admin_create_bike_year(
    model_id: str,
    payload: AdminBikeYearCreate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(model_id)
    if not uid:
        raise NotFoundError(message="Bike model not found")
    by = BikeYear(bike_model_id=uid, year=payload.year, is_active=payload.is_active)
    db.add(by)
    await db.flush()
    await cache_delete_pattern("bike_brands:*")
    return ok_response(data={"id": str(by.id), "year": by.year}, message="Bike year created", request=request)


@router.get("/bike-years/{year_id}")
@router.patch("/bike-years/{year_id}")
@router.delete("/bike-years/{year_id}")
async def admin_bike_year_ops(
    year_id: str,
    request: Request,
    payload: Optional[AdminBikeYearCreate] = None,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(year_id)
    by = (await db.execute(select(BikeYear).where(BikeYear.id == uid, BikeYear.deleted_at.is_(None)))).scalar_one_or_none()
    if by is None:
        raise NotFoundError(message="Bike year not found")
    if request.method == "DELETE":
        by.is_active = False
        by.deleted_at = datetime.now(timezone.utc)
        await db.flush()
        await cache_delete_pattern("bike_brands:*")
        return ok_response(message="Bike year deactivated", request=request)
    if request.method == "PATCH" and payload is not None:
        by.year = payload.year
        by.is_active = payload.is_active
        await db.flush()
        await cache_delete_pattern("bike_brands:*")
    return ok_response(data={"id": str(by.id), "year": by.year}, message="Bike year", request=request)


@router.get("/bike-years/{year_id}/variants")
async def admin_list_bike_variants(
    year_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(year_id)
    res = await db.execute(
        select(BikeVariant).where(BikeVariant.bike_year_id == uid, BikeVariant.deleted_at.is_(None))
    )
    return ok_response(
        data=[{"id": str(v.id), "name": v.name, "engine": v.engine, "cc": v.cc} for v in res.scalars().all()],
        message="Bike variants retrieved",
        request=request,
    )


@router.post("/bike-years/{year_id}/variants", status_code=201)
async def admin_create_bike_variant(
    year_id: str,
    payload: AdminBikeVariantCreate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(year_id)
    if not uid:
        raise NotFoundError(message="Bike year not found")
    bv = BikeVariant(
        bike_year_id=uid,
        name=payload.name.strip(),
        slug=payload.slug or make_slug(payload.name),
        engine=payload.engine,
        cc=payload.cc,
        fuel_type=payload.fuel_type,
        transmission=payload.transmission,
        is_active=payload.is_active,
    )
    db.add(bv)
    await db.flush()
    await cache_delete_pattern("bike_brands:*")
    return ok_response(data={"id": str(bv.id), "name": bv.name, "cc": bv.cc}, message="Bike variant created", request=request)


@router.get("/bike-variants/{variant_id}")
@router.patch("/bike-variants/{variant_id}")
@router.delete("/bike-variants/{variant_id}")
async def admin_bike_variant_ops(
    variant_id: str,
    request: Request,
    payload: Optional[AdminBikeVariantCreate] = None,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(variant_id)
    bv = (await db.execute(select(BikeVariant).where(BikeVariant.id == uid, BikeVariant.deleted_at.is_(None)))).scalar_one_or_none()
    if bv is None:
        raise NotFoundError(message="Bike variant not found")
    if request.method == "DELETE":
        bv.is_active = False
        bv.deleted_at = datetime.now(timezone.utc)
        await db.flush()
        await cache_delete_pattern("bike_brands:*")
        return ok_response(message="Bike variant deactivated", request=request)
    if request.method == "PATCH" and payload is not None:
        bv.name = payload.name.strip()
        bv.engine = payload.engine
        bv.cc = payload.cc
        await db.flush()
        await cache_delete_pattern("bike_brands:*")
    return ok_response(data={"id": str(bv.id), "name": bv.name, "cc": bv.cc}, message="Bike variant", request=request)


# -----------------------------------------------------------------------------
# Compatibility CRUD
# -----------------------------------------------------------------------------
@router.get("/compatibility")
async def admin_list_compatibilities(
    request: Request,
    product_id: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(ProductCompatibility).options(
        selectinload(ProductCompatibility.product),
        selectinload(ProductCompatibility.bike_brand),
        selectinload(ProductCompatibility.bike_model),
        selectinload(ProductCompatibility.bike_year),
        selectinload(ProductCompatibility.bike_variant),
    )
    if product_id:
        pid = try_parse_uuid(product_id)
        if pid:
            stmt = stmt.where(ProductCompatibility.product_id == pid)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    res = await db.execute(stmt.offset((page - 1) * limit).limit(limit))
    data = [
        {
            "id": str(c.id),
            "product_id": str(c.product_id),
            "product_name": c.product.name if c.product else "",
            "bike_brand": c.bike_brand.name if c.bike_brand else "",
            "bike_model": c.bike_model.name if c.bike_model else "",
            "year": c.bike_year.year if c.bike_year else None,
            "variant": c.bike_variant.name if c.bike_variant else None,
            "compatibility": c.compatibility.value,
        }
        for c in res.scalars().all()
    ]
    return ok_response(
        data=data,
        message="Compatibilities retrieved",
        meta=build_pagination_meta(page, limit, total),
        request=request,
    )


@router.post("/compatibility", status_code=201)
async def admin_create_compatibility(
    payload: AdminCompatibilityCreate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    comp = ProductCompatibility(
        product_id=uuid.UUID(payload.product_id),
        bike_brand_id=uuid.UUID(payload.bike_brand_id),
        bike_model_id=uuid.UUID(payload.bike_model_id),
        bike_year_id=uuid.UUID(payload.bike_year_id),
        bike_variant_id=try_parse_uuid(payload.bike_variant_id) if payload.bike_variant_id else None,
        year_from=payload.year_from,
        year_to=payload.year_to,
        compatibility=payload.compatibility,
        notes=payload.notes,
        verified_by=current_user.id,
        verified_at=datetime.now(timezone.utc),
    )
    db.add(comp)
    await db.flush()
    await cache_delete_pattern("products:*")
    return ok_response(data={"id": str(comp.id)}, message="Compatibility created", request=request)


@router.post("/compatibility/bulk", status_code=201)
async def admin_bulk_compatibility(
    payload: AdminCompatibilityBulkCreate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    created = 0
    for item in payload.items:
        db.add(
            ProductCompatibility(
                product_id=uuid.UUID(item.product_id),
                bike_brand_id=uuid.UUID(item.bike_brand_id),
                bike_model_id=uuid.UUID(item.bike_model_id),
                bike_year_id=uuid.UUID(item.bike_year_id),
                bike_variant_id=try_parse_uuid(item.bike_variant_id) if item.bike_variant_id else None,
                compatibility=item.compatibility,
                verified_by=current_user.id,
                verified_at=datetime.now(timezone.utc),
            )
        )
        created += 1
    await db.flush()
    await cache_delete_pattern("products:*")
    return ok_response(data={"created": created}, message="Bulk compatibility added", request=request)


@router.delete("/compatibility/{comp_id}")
async def admin_delete_compatibility(
    comp_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(comp_id)
    comp = (await db.execute(select(ProductCompatibility).where(ProductCompatibility.id == uid))).scalar_one_or_none()
    if comp is None:
        raise NotFoundError(message="Compatibility record not found")
    await db.delete(comp)
    await db.flush()
    await cache_delete_pattern("products:*")
    return ok_response(message="Compatibility removed", request=request)


# -----------------------------------------------------------------------------
# Inventory Management
# -----------------------------------------------------------------------------
@router.get("/inventory")
async def admin_list_inventory(
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(Inventory, Product)
        .join(Product, Inventory.product_id == Product.id)
        .where(Product.deleted_at.is_(None))
    )
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    res = await db.execute(stmt.order_by(Inventory.available_quantity.asc()).offset((page - 1) * limit).limit(limit))
    data = [
        {
            "id": str(inv.id),
            "product_id": str(inv.product_id),
            "sku": prod.sku,
            "product_name": prod.name,
            "available_quantity": inv.available_quantity,
            "reserved_quantity": inv.reserved_quantity,
            "damaged_quantity": inv.damaged_quantity,
            "returned_quantity": inv.returned_quantity,
            "reorder_point": inv.reorder_point,
            "last_restocked_at": inv.last_restocked_at,
        }
        for inv, prod in res.all()
    ]
    return ok_response(
        data=data,
        message="Inventory retrieved",
        meta=build_pagination_meta(page, limit, total),
        request=request,
    )


@router.get("/inventory/low-stock")
async def admin_low_stock_inventory(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Inventory, Product)
        .join(Product, Inventory.product_id == Product.id)
        .where(
            Product.deleted_at.is_(None),
            Inventory.available_quantity > 0,
            Inventory.available_quantity <= Inventory.reorder_point,
        )
        .order_by(Inventory.available_quantity.asc())
    )
    data = [
        {
            "product_id": str(prod.id),
            "sku": prod.sku,
            "name": prod.name,
            "available_quantity": inv.available_quantity,
            "reorder_point": inv.reorder_point,
        }
        for inv, prod in res.all()
    ]
    return ok_response(data=data, message="Low stock items retrieved", request=request)


@router.get("/inventory/out-of-stock")
async def admin_out_of_stock_inventory(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Inventory, Product)
        .join(Product, Inventory.product_id == Product.id)
        .where(Product.deleted_at.is_(None), Inventory.available_quantity == 0)
    )
    data = [
        {"product_id": str(prod.id), "sku": prod.sku, "name": prod.name, "available_quantity": 0}
        for _, prod in res.all()
    ]
    return ok_response(data=data, message="Out of stock items retrieved", request=request)


@router.get("/inventory/history/{product_id}")
async def admin_inventory_history(
    product_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(product_id)
    if not uid:
        raise NotFoundError(message="Product not found")
    res = await db.execute(
        select(InventoryTransaction)
        .where(InventoryTransaction.product_id == uid)
        .order_by(InventoryTransaction.created_at.desc())
        .limit(100)
    )
    data = [
        {
            "id": str(t.id),
            "type": t.type.value,
            "quantity_change": t.quantity_change,
            "quantity_before": t.quantity_before,
            "quantity_after": t.quantity_after,
            "reference_type": t.reference_type,
            "notes": t.notes,
            "created_at": t.created_at,
        }
        for t in res.scalars().all()
    ]
    return ok_response(data=data, message="Inventory history retrieved", request=request)


@router.patch("/inventory/{product_id}/adjust")
async def admin_adjust_inventory(
    product_id: str,
    payload: InventoryAdjustRequest,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(product_id)
    if not uid:
        raise NotFoundError(message="Product not found")
    inv = await adjust_inventory_admin(
        db,
        product_id=uid,
        quantity_change=payload.quantity_change,
        tx_type=payload.type,
        notes=payload.notes,
        performed_by=current_user.id,
    )
    await cache_delete_pattern("products:*")
    await record_audit_log(
        db,
        action="inventory_adjust",
        resource_type="inventory",
        user_id=current_user.id,
        resource_id=inv.id,
        new_values={"product_id": str(uid), "quantity_change": payload.quantity_change, "available": inv.available_quantity},
        request=request,
    )
    return ok_response(
        data={
            "product_id": str(inv.product_id),
            "available_quantity": inv.available_quantity,
            "reserved_quantity": inv.reserved_quantity,
            "damaged_quantity": inv.damaged_quantity,
        },
        message="Inventory adjusted",
        request=request,
    )
