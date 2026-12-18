"""
Customer wishlist endpoints (/api/v1/wishlist).
"""
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import NotFoundError
from app.core.permissions import require_customer
from app.database.session import get_db
from app.models.cart import Wishlist, WishlistItem
from app.models.catalog import Product
from app.models.user import User
from app.schemas.cart import WishlistAddRequest
from app.schemas.common import ok_response
from app.services import cart_service
from app.services.catalog_service import serialize_product_summary
from app.utils.helpers import try_parse_uuid

router = APIRouter(prefix="/wishlist", tags=["Wishlist"])


async def _get_or_create_wishlist(db: AsyncSession, user: User) -> Wishlist:
    res = await db.execute(select(Wishlist).where(Wishlist.user_id == user.id))
    wl = res.scalar_one_or_none()
    if wl is None:
        wl = Wishlist(user_id=user.id)
        db.add(wl)
        await db.flush()
    return wl


async def _resolve_product(db: AsyncSession, identifier: str) -> Product:
    uid = try_parse_uuid(identifier)
    stmt = (
        select(Product)
        .options(selectinload(Product.brand), selectinload(Product.category), selectinload(Product.images))
        .where(Product.deleted_at.is_(None), Product.is_active.is_(True))
    )
    stmt = stmt.where(Product.id == uid if uid else Product.slug == identifier)
    prod = (await db.execute(stmt)).scalar_one_or_none()
    if prod is None:
        raise NotFoundError(message="Product not found", resource_type="product")
    return prod


@router.get("")
async def get_wishlist(
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    wl = await _get_or_create_wishlist(db, current_user)
    res = await db.execute(
        select(WishlistItem)
        .options(
            selectinload(WishlistItem.product).selectinload(Product.brand),
            selectinload(WishlistItem.product).selectinload(Product.category),
            selectinload(WishlistItem.product).selectinload(Product.images),
        )
        .where(WishlistItem.wishlist_id == wl.id)
        .order_by(WishlistItem.added_at.desc())
    )
    items = [
        {
            "id": str(wi.id),
            "product_id": str(wi.product_id),
            "product": serialize_product_summary(wi.product),
            "added_at": wi.added_at,
        }
        for wi in res.scalars().all()
        if wi.product and wi.product.deleted_at is None
    ]
    return ok_response(data=items, message="Wishlist retrieved", request=request)


@router.post("/items", status_code=201)
async def add_to_wishlist(
    payload: WishlistAddRequest,
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    prod = await _resolve_product(db, payload.product_id)
    wl = await _get_or_create_wishlist(db, current_user)
    existing = (
        await db.execute(
            select(WishlistItem).where(
                WishlistItem.wishlist_id == wl.id, WishlistItem.product_id == prod.id
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        existing = WishlistItem(wishlist_id=wl.id, product_id=prod.id)
        db.add(existing)
        await db.flush()
    return ok_response(
        data={
            "id": str(existing.id),
            "product_id": str(prod.id),
            "product": serialize_product_summary(prod),
            "added_at": existing.added_at,
        },
        message="Added to wishlist",
        request=request,
    )


@router.delete("/items/{product_id}")
async def remove_from_wishlist(
    product_id: str,
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    prod = await _resolve_product(db, product_id)
    wl = await _get_or_create_wishlist(db, current_user)
    existing = (
        await db.execute(
            select(WishlistItem).where(
                WishlistItem.wishlist_id == wl.id, WishlistItem.product_id == prod.id
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        await db.delete(existing)
        await db.flush()
    return ok_response(message="Removed from wishlist", request=request)


@router.post("/items/{product_id}/move-to-cart")
async def move_wishlist_to_cart(
    product_id: str,
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    prod = await _resolve_product(db, product_id)
    wl = await _get_or_create_wishlist(db, current_user)
    existing = (
        await db.execute(
            select(WishlistItem).where(
                WishlistItem.wishlist_id == wl.id, WishlistItem.product_id == prod.id
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        await db.delete(existing)
        await db.flush()

    cart_data = await cart_service.add_cart_item(
        db,
        user=current_user,
        session_id=None,
        product_id=str(prod.id),
        quantity=1,
    )
    return ok_response(data=cart_data, message="Moved to cart", request=request)


@router.get("/check/{product_id}")
async def check_wishlist_status(
    product_id: str,
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    prod = await _resolve_product(db, product_id)
    wl = await _get_or_create_wishlist(db, current_user)
    existing = (
        await db.execute(
            select(WishlistItem).where(
                WishlistItem.wishlist_id == wl.id, WishlistItem.product_id == prod.id
            )
        )
    ).scalar_one_or_none()
    return ok_response(
        data={"is_wishlisted": existing is not None},
        message="Wishlist status checked",
        request=request,
    )
