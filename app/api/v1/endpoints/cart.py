"""
Shopping cart and coupon API endpoints (/api/v1/cart).
"""
from typing import Optional

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.dependencies.auth import get_cart_session_id, get_current_user_optional
from app.models.user import User
from app.schemas.cart import AddToCartRequest, ApplyCouponRequest, UpdateCartItemRequest
from app.schemas.common import ok_response
from app.services import cart_service

router = APIRouter(prefix="/cart", tags=["Shopping Cart"])


@router.get("")
async def get_cart(
    request: Request,
    current_user: Optional[User] = Depends(get_current_user_optional),
    session_id: Optional[str] = Depends(get_cart_session_id),
    db: AsyncSession = Depends(get_db),
):
    cart = await cart_service.get_or_create_cart(db, user=current_user, session_id=session_id)
    data = await cart_service.serialize_cart(
        db, cart, user_id=current_user.id if current_user else None
    )
    return ok_response(data=data, message="Cart retrieved", request=request)


@router.post("/items", status_code=201)
async def add_to_cart(
    payload: AddToCartRequest,
    request: Request,
    current_user: Optional[User] = Depends(get_current_user_optional),
    session_id: Optional[str] = Depends(get_cart_session_id),
    db: AsyncSession = Depends(get_db),
):
    data = await cart_service.add_cart_item(
        db,
        user=current_user,
        session_id=session_id,
        product_id=payload.product_id,
        quantity=payload.quantity,
        selected_variant=payload.selected_variant,
    )
    return ok_response(data=data, message="Item added to cart", request=request)


@router.patch("/items/{product_id}")
async def update_cart_item(
    product_id: str,
    payload: UpdateCartItemRequest,
    request: Request,
    current_user: Optional[User] = Depends(get_current_user_optional),
    session_id: Optional[str] = Depends(get_cart_session_id),
    db: AsyncSession = Depends(get_db),
):
    data = await cart_service.update_cart_item_qty(
        db,
        user=current_user,
        session_id=session_id,
        product_id=product_id,
        quantity=payload.quantity,
    )
    return ok_response(data=data, message="Cart updated", request=request)


@router.delete("/items/{product_id}")
async def remove_cart_item(
    product_id: str,
    request: Request,
    current_user: Optional[User] = Depends(get_current_user_optional),
    session_id: Optional[str] = Depends(get_cart_session_id),
    db: AsyncSession = Depends(get_db),
):
    data = await cart_service.remove_cart_item(
        db, user=current_user, session_id=session_id, product_id=product_id
    )
    return ok_response(data=data, message="Item removed from cart", request=request)


@router.delete("")
async def clear_cart(
    request: Request,
    current_user: Optional[User] = Depends(get_current_user_optional),
    session_id: Optional[str] = Depends(get_cart_session_id),
    db: AsyncSession = Depends(get_db),
):
    data = await cart_service.clear_cart(db, user=current_user, session_id=session_id)
    return ok_response(data=data, message="Cart cleared", request=request)


@router.post("/coupon")
async def apply_coupon(
    payload: ApplyCouponRequest,
    request: Request,
    current_user: Optional[User] = Depends(get_current_user_optional),
    session_id: Optional[str] = Depends(get_cart_session_id),
    db: AsyncSession = Depends(get_db),
):
    data = await cart_service.apply_cart_coupon(
        db, user=current_user, session_id=session_id, code=payload.code
    )
    return ok_response(data=data, message="Coupon applied", request=request)


@router.delete("/coupon")
async def remove_coupon(
    request: Request,
    current_user: Optional[User] = Depends(get_current_user_optional),
    session_id: Optional[str] = Depends(get_cart_session_id),
    db: AsyncSession = Depends(get_db),
):
    data = await cart_service.remove_cart_coupon(db, user=current_user, session_id=session_id)
    return ok_response(data=data, message="Coupon removed", request=request)


@router.post("/items/{product_id}/save-for-later")
async def save_for_later(
    product_id: str,
    request: Request,
    current_user: Optional[User] = Depends(get_current_user_optional),
    session_id: Optional[str] = Depends(get_cart_session_id),
    db: AsyncSession = Depends(get_db),
):
    data = await cart_service.save_item_for_later(
        db, user=current_user, session_id=session_id, product_id=product_id
    )
    return ok_response(data=data, message="Item saved for later", request=request)


@router.post("/saved-for-later/{product_id}/move-to-cart")
async def move_saved_to_cart(
    product_id: str,
    request: Request,
    current_user: Optional[User] = Depends(get_current_user_optional),
    session_id: Optional[str] = Depends(get_cart_session_id),
    db: AsyncSession = Depends(get_db),
):
    data = await cart_service.move_saved_to_cart(
        db, user=current_user, session_id=session_id, product_id=product_id
    )
    return ok_response(data=data, message="Item moved to cart", request=request)
