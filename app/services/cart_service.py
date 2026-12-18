"""
Shopping cart, coupon validation, saved-for-later, and pricing calculation service.
"""
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.constants import (
    DEFAULT_GST_RATE,
    EXPRESS_SHIPPING_COST,
    FREE_SHIPPING_THRESHOLD,
    STANDARD_SHIPPING_COST,
)
from app.core.exceptions import (
    CouponInvalidError,
    CouponLimitExceededError,
    InsufficientStockError,
    NotFoundError,
    ValidationError,
)
from app.models.cart import Cart, CartItem, Coupon, CouponUsage, SavedForLaterItem
from app.models.catalog import Product
from app.models.enums import CouponType
from app.models.order import Order
from app.models.user import User
from app.services.catalog_service import serialize_product_summary
from app.utils.helpers import round_money, try_parse_uuid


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


async def get_or_create_cart(
    db: AsyncSession,
    *,
    user: Optional[User],
    session_id: Optional[str],
) -> Cart:
    """Resolve or create Cart for authenticated user or anonymous session."""
    if user is not None:
        res = await db.execute(select(Cart).where(Cart.user_id == user.id))
        cart = res.scalar_one_or_none()
        if cart is None:
            cart = Cart(user_id=user.id)
            db.add(cart)
            await db.flush()
    elif session_id:
        res = await db.execute(select(Cart).where(Cart.session_id == session_id))
        cart = res.scalar_one_or_none()
        if cart is None:
            cart = Cart(session_id=session_id)
            db.add(cart)
            await db.flush()
    else:
        raise ValidationError(
            message="Authentication or X-Session-Id header is required for cart operations"
        )
    return cart


async def _load_cart_full(db: AsyncSession, cart_id: uuid.UUID) -> Cart:
    res = await db.execute(
        select(Cart)
        .options(
            selectinload(Cart.coupon),
            selectinload(Cart.items)
            .selectinload(CartItem.product)
            .selectinload(Product.brand),
            selectinload(Cart.items)
            .selectinload(CartItem.product)
            .selectinload(Product.category),
            selectinload(Cart.items)
            .selectinload(CartItem.product)
            .selectinload(Product.images),
            selectinload(Cart.saved_items)
            .selectinload(SavedForLaterItem.product)
            .selectinload(Product.brand),
            selectinload(Cart.saved_items)
            .selectinload(SavedForLaterItem.product)
            .selectinload(Product.category),
            selectinload(Cart.saved_items)
            .selectinload(SavedForLaterItem.product)
            .selectinload(Product.images),
        )
        .where(Cart.id == cart_id)
        .execution_options(populate_existing=True)
    )
    return res.scalar_one()


async def validate_and_compute_coupon_discount(
    db: AsyncSession,
    *,
    code: str,
    subtotal: Decimal,
    items: list[CartItem],
    user_id: Optional[uuid.UUID],
    raise_on_invalid: bool = True,
) -> tuple[Optional[Coupon], Decimal]:
    """Validate coupon rules and return (Coupon, discount_amount)."""
    clean_code = code.strip().upper()
    res = await db.execute(
        select(Coupon).where(func.upper(Coupon.code) == clean_code, Coupon.deleted_at.is_(None))
    )
    coupon = res.scalar_one_or_none()
    now = datetime.now(timezone.utc)

    if coupon is None or not coupon.is_active:
        if raise_on_invalid:
            raise CouponInvalidError(message="Invalid or inactive coupon code")
        return None, Decimal("0.00")

    if not (coupon.valid_from <= now <= coupon.valid_until):
        if raise_on_invalid:
            raise CouponInvalidError(message="Coupon has expired or is not yet active")
        return None, Decimal("0.00")

    if coupon.usage_limit is not None and coupon.used_count >= coupon.usage_limit:
        if raise_on_invalid:
            raise CouponLimitExceededError(message="Coupon total usage limit reached")
        return None, Decimal("0.00")

    if user_id is not None:
        used_by_user = (
            await db.execute(
                select(func.count(CouponUsage.id)).where(
                    CouponUsage.coupon_id == coupon.id, CouponUsage.user_id == user_id
                )
            )
        ).scalar_one()
        if used_by_user >= coupon.per_user_limit:
            if raise_on_invalid:
                raise CouponLimitExceededError(message="You have already used this coupon")
            return None, Decimal("0.00")

        if coupon.new_users_only:
            orders_cnt = (
                await db.execute(
                    select(func.count(Order.id)).where(
                        Order.user_id == user_id, Order.deleted_at.is_(None)
                    )
                )
            ).scalar_one()
            if orders_cnt > 0:
                if raise_on_invalid:
                    raise CouponInvalidError(message="Coupon is valid for first-time orders only")
                return None, Decimal("0.00")

    if subtotal < Decimal(coupon.min_order_amount):
        if raise_on_invalid:
            raise CouponInvalidError(
                message=f"Minimum order amount of INR {coupon.min_order_amount} required for {coupon.code}"
            )
        return None, Decimal("0.00")

    # Compute eligible subtotal if brand/category/product restrictions exist
    eligible_subtotal = Decimal("0.00")
    for item in items:
        p = item.product
        if coupon.applicable_products and p.id not in coupon.applicable_products:
            continue
        if coupon.applicable_brands and p.brand_id not in coupon.applicable_brands:
            continue
        if coupon.applicable_categories and p.category_id not in coupon.applicable_categories:
            continue
        if coupon.excluded_products and p.id in coupon.excluded_products:
            continue
        if coupon.excluded_brands and p.brand_id in coupon.excluded_brands:
            continue
        if coupon.excluded_categories and p.category_id in coupon.excluded_categories:
            continue
        eligible_subtotal += Decimal(p.price) * item.quantity

    if eligible_subtotal <= 0:
        if raise_on_invalid:
            raise CouponInvalidError(message="Coupon is not applicable to the items in your cart")
        return None, Decimal("0.00")

    if coupon.type == CouponType.PERCENTAGE:
        discount = round_money((eligible_subtotal * Decimal(coupon.value)) / Decimal("100"))
        if coupon.max_discount_amount is not None:
            discount = min(discount, Decimal(coupon.max_discount_amount))
    else:
        discount = min(Decimal(coupon.value), eligible_subtotal)

    return coupon, round_money(discount)


def compute_shipping_and_totals(
    *,
    subtotal: Decimal,
    discount: Decimal,
    delivery_method: str = "standard",
    shipping_cost_override: Optional[Decimal] = None,
    free_threshold: Decimal = FREE_SHIPPING_THRESHOLD,
    gst_rate: Decimal = DEFAULT_GST_RATE,
) -> dict[str, Decimal]:
    """Compute canonical server-side order/cart totals."""
    if subtotal <= 0:
        return {
            "subtotal": Decimal("0.00"),
            "discount": Decimal("0.00"),
            "shipping": Decimal("0.00"),
            "tax": Decimal("0.00"),
            "total": Decimal("0.00"),
        }

    if delivery_method == "express":
        shipping = shipping_cost_override if shipping_cost_override is not None else EXPRESS_SHIPPING_COST
    elif subtotal >= free_threshold:
        shipping = Decimal("0.00")
    else:
        shipping = shipping_cost_override if shipping_cost_override is not None else STANDARD_SHIPPING_COST

    taxable = max(Decimal("0.00"), subtotal - discount)
    tax = round_money(taxable * (gst_rate / Decimal("100")))
    total = round_money(taxable + shipping + tax)
    return {
        "subtotal": round_money(subtotal),
        "discount": round_money(discount),
        "shipping": round_money(shipping),
        "tax": tax,
        "total": total,
    }


async def serialize_cart(
    db: AsyncSession,
    cart: Cart,
    *,
    user_id: Optional[uuid.UUID],
) -> dict[str, Any]:
    """Load cart items and serialize with recalculated totals."""
    full_cart = await _load_cart_full(db, cart.id)
    active_items = [
        i for i in full_cart.items if i.product and i.product.deleted_at is None and i.product.is_active
    ]

    subtotal = sum((Decimal(i.product.price) * i.quantity for i in active_items), Decimal("0.00"))
    item_count = sum(i.quantity for i in active_items)

    discount = Decimal("0.00")
    coupon_code: Optional[str] = None
    if full_cart.coupon is not None and active_items:
        coupon, discount = await validate_and_compute_coupon_discount(
            db,
            code=full_cart.coupon.code,
            subtotal=subtotal,
            items=active_items,
            user_id=user_id,
            raise_on_invalid=False,
        )
        if coupon is not None:
            coupon_code = coupon.code
        else:
            full_cart.coupon_id = None
            await db.flush()

    totals = compute_shipping_and_totals(subtotal=subtotal, discount=discount)
    return {
        "id": str(full_cart.id),
        "items": [
            {
                "id": str(i.id),
                "product_id": str(i.product_id),
                "product": serialize_product_summary(i.product),
                "quantity": i.quantity,
                "selected_variant": i.selected_variant,
                "added_at": i.added_at,
                "price_at_add": float(i.price_at_add),
                "current_price": float(i.product.price),
                "stock_available": i.product.stock_quantity,
            }
            for i in active_items
        ],
        "saved_for_later": [
            serialize_product_summary(s.product)
            for s in full_cart.saved_items
            if s.product and s.product.deleted_at is None and s.product.is_active
        ],
        "coupon_code": coupon_code,
        "coupon_discount": float(totals["discount"]),
        "subtotal": float(totals["subtotal"]),
        "discount": float(totals["discount"]),
        "shipping": float(totals["shipping"]),
        "tax": float(totals["tax"]),
        "total": float(totals["total"]),
        "item_count": item_count,
        "updated_at": full_cart.updated_at,
    }


async def add_cart_item(
    db: AsyncSession,
    *,
    user: Optional[User],
    session_id: Optional[str],
    product_id: str,
    quantity: int,
    selected_variant: Optional[str] = None,
) -> dict[str, Any]:
    product = await _resolve_product(db, product_id)
    if product.stock_quantity < quantity:
        raise InsufficientStockError(
            message=f"Only {product.stock_quantity} units available for {product.name}",
            product_id=str(product.id),
            requested=quantity,
            available=product.stock_quantity,
        )

    cart = await get_or_create_cart(db, user=user, session_id=session_id)
    res = await db.execute(
        select(CartItem).where(CartItem.cart_id == cart.id, CartItem.product_id == product.id)
    )
    item = res.scalar_one_or_none()
    if item is not None:
        new_qty = item.quantity + quantity
        if new_qty > product.stock_quantity:
            raise InsufficientStockError(
                message=f"Only {product.stock_quantity} units available for {product.name}",
                product_id=str(product.id),
                requested=new_qty,
                available=product.stock_quantity,
            )
        item.quantity = new_qty
        item.price_at_add = product.price
        if selected_variant:
            item.selected_variant = selected_variant
    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                product_id=product.id,
                quantity=quantity,
                price_at_add=product.price,
                selected_variant=selected_variant,
            )
        )
    await db.flush()
    return await serialize_cart(db, cart, user_id=user.id if user else None)


async def update_cart_item_qty(
    db: AsyncSession,
    *,
    user: Optional[User],
    session_id: Optional[str],
    product_id: str,
    quantity: int,
) -> dict[str, Any]:
    product = await _resolve_product(db, product_id)
    cart = await get_or_create_cart(db, user=user, session_id=session_id)
    res = await db.execute(
        select(CartItem).where(CartItem.cart_id == cart.id, CartItem.product_id == product.id)
    )
    item = res.scalar_one_or_none()
    if item is None:
        raise NotFoundError(message="Item not found in cart", resource_type="cart_item")

    if quantity <= 0:
        await db.delete(item)
    else:
        if quantity > product.stock_quantity:
            raise InsufficientStockError(
                message=f"Only {product.stock_quantity} units available for {product.name}",
                product_id=str(product.id),
                requested=quantity,
                available=product.stock_quantity,
            )
        item.quantity = quantity
    await db.flush()
    return await serialize_cart(db, cart, user_id=user.id if user else None)


async def remove_cart_item(
    db: AsyncSession,
    *,
    user: Optional[User],
    session_id: Optional[str],
    product_id: str,
) -> dict[str, Any]:
    product = await _resolve_product(db, product_id)
    cart = await get_or_create_cart(db, user=user, session_id=session_id)
    res = await db.execute(
        select(CartItem).where(CartItem.cart_id == cart.id, CartItem.product_id == product.id)
    )
    item = res.scalar_one_or_none()
    if item is not None:
        await db.delete(item)
        await db.flush()
    return await serialize_cart(db, cart, user_id=user.id if user else None)


async def clear_cart(
    db: AsyncSession,
    *,
    user: Optional[User],
    session_id: Optional[str],
) -> dict[str, Any]:
    cart = await get_or_create_cart(db, user=user, session_id=session_id)
    res = await db.execute(select(CartItem).where(CartItem.cart_id == cart.id))
    for item in res.scalars().all():
        await db.delete(item)
    cart.coupon_id = None
    await db.flush()
    return await serialize_cart(db, cart, user_id=user.id if user else None)


async def apply_cart_coupon(
    db: AsyncSession,
    *,
    user: Optional[User],
    session_id: Optional[str],
    code: str,
) -> dict[str, Any]:
    cart = await get_or_create_cart(db, user=user, session_id=session_id)
    full_cart = await _load_cart_full(db, cart.id)
    active_items = [
        i for i in full_cart.items if i.product and i.product.deleted_at is None and i.product.is_active
    ]
    if not active_items:
        raise CouponInvalidError(message="Cannot apply coupon to an empty cart")

    subtotal = sum((Decimal(i.product.price) * i.quantity for i in active_items), Decimal("0.00"))
    coupon, _ = await validate_and_compute_coupon_discount(
        db,
        code=code,
        subtotal=subtotal,
        items=active_items,
        user_id=user.id if user else None,
        raise_on_invalid=True,
    )
    full_cart.coupon_id = coupon.id
    full_cart.coupon = coupon
    await db.flush()
    return await serialize_cart(db, full_cart, user_id=user.id if user else None)


async def remove_cart_coupon(
    db: AsyncSession,
    *,
    user: Optional[User],
    session_id: Optional[str],
) -> dict[str, Any]:
    cart = await get_or_create_cart(db, user=user, session_id=session_id)
    cart.coupon_id = None
    cart.coupon = None
    await db.flush()
    return await serialize_cart(db, cart, user_id=user.id if user else None)


async def save_item_for_later(
    db: AsyncSession,
    *,
    user: Optional[User],
    session_id: Optional[str],
    product_id: str,
) -> dict[str, Any]:
    product = await _resolve_product(db, product_id)
    cart = await get_or_create_cart(db, user=user, session_id=session_id)
    ci_res = await db.execute(
        select(CartItem).where(CartItem.cart_id == cart.id, CartItem.product_id == product.id)
    )
    ci = ci_res.scalar_one_or_none()
    if ci is not None:
        await db.delete(ci)

    s_res = await db.execute(
        select(SavedForLaterItem).where(
            SavedForLaterItem.cart_id == cart.id, SavedForLaterItem.product_id == product.id
        )
    )
    if s_res.scalar_one_or_none() is None:
        db.add(SavedForLaterItem(cart_id=cart.id, product_id=product.id))
    await db.flush()
    return await serialize_cart(db, cart, user_id=user.id if user else None)


async def move_saved_to_cart(
    db: AsyncSession,
    *,
    user: Optional[User],
    session_id: Optional[str],
    product_id: str,
) -> dict[str, Any]:
    product = await _resolve_product(db, product_id)
    cart = await get_or_create_cart(db, user=user, session_id=session_id)
    s_res = await db.execute(
        select(SavedForLaterItem).where(
            SavedForLaterItem.cart_id == cart.id, SavedForLaterItem.product_id == product.id
        )
    )
    saved = s_res.scalar_one_or_none()
    if saved is not None:
        await db.delete(saved)
        await db.flush()
    return await add_cart_item(
        db,
        user=user,
        session_id=session_id,
        product_id=str(product.id),
        quantity=1,
    )
