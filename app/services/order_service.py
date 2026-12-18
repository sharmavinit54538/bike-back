"""
Checkout validation, totals calculation, idempotent order creation, and order lifecycle service.
"""
import hashlib
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional

from fastapi import Request
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.endpoints.customers import check_pincode_serviceability
from app.core.exceptions import (
    AddressNotServiceableError,
    IdempotencyKeyError,
    InsufficientStockError,
    InvalidStatusTransitionError,
    NotFoundError,
    OrderNotCancellableError,
    ValidationError,
)
from app.models.cart import Cart, CartItem, CouponUsage
from app.models.catalog import Product
from app.models.content_system import IdempotencyKey, Notification, OutboxEvent
from app.models.enums import NotificationType, OrderStatus, PaymentMethod, PaymentStatus
from app.models.order import (
    Order,
    OrderAddress,
    OrderItem,
    OrderStatusHistory,
    Payment,
    PaymentTransaction,
)
from app.models.user import Address, CustomerProfile, User
from app.services.cart_service import (
    compute_shipping_and_totals,
    validate_and_compute_coupon_discount,
)
from app.services.email_service import send_email
from app.services.inventory_service import (
    fulfill_reservations_for_reference,
    release_reservations_for_reference,
    reserve_stock_for_reference,
)
from app.utils.helpers import round_money, try_parse_uuid

VALID_ORDER_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.PENDING: {OrderStatus.CONFIRMED, OrderStatus.CANCELLED},
    OrderStatus.CONFIRMED: {OrderStatus.PROCESSING, OrderStatus.CANCELLED},
    OrderStatus.PROCESSING: {OrderStatus.PACKED, OrderStatus.CANCELLED},
    OrderStatus.PACKED: {OrderStatus.READY_FOR_PICKUP, OrderStatus.CANCELLED},
    OrderStatus.READY_FOR_PICKUP: {OrderStatus.ASSIGNED, OrderStatus.CANCELLED},
    OrderStatus.ASSIGNED: {OrderStatus.PICKED_UP, OrderStatus.CANCELLED},
    OrderStatus.PICKED_UP: {OrderStatus.OUT_FOR_DELIVERY},
    OrderStatus.OUT_FOR_DELIVERY: {OrderStatus.DELIVERED, OrderStatus.DELIVERY_FAILED},
    OrderStatus.DELIVERY_FAILED: {OrderStatus.RESCHEDULED, OrderStatus.ASSIGNED},
    OrderStatus.RESCHEDULED: {OrderStatus.ASSIGNED, OrderStatus.CANCELLED},
    OrderStatus.DELIVERED: {OrderStatus.RETURN_REQUESTED},
    OrderStatus.RETURN_REQUESTED: {OrderStatus.RETURN_APPROVED, OrderStatus.RETURN_REJECTED},
    OrderStatus.RETURN_APPROVED: {OrderStatus.RETURN_PICKED_UP},
    OrderStatus.RETURN_PICKED_UP: {OrderStatus.RETURNED},
    OrderStatus.CANCELLED: set(),
    OrderStatus.RETURN_REJECTED: set(),
    OrderStatus.RETURNED: set(),
}

CANCELLABLE_STATUSES = {
    OrderStatus.PENDING,
    OrderStatus.CONFIRMED,
    OrderStatus.PROCESSING,
    OrderStatus.PACKED,
}


def assert_order_transition(current: OrderStatus, target: OrderStatus) -> None:
    """Validate order status transition against state machine."""
    allowed = VALID_ORDER_TRANSITIONS.get(current, set())
    if target not in allowed:
        raise InvalidStatusTransitionError(
            message=f"Cannot transition order from '{current.value}' to '{target.value}'",
            current_status=current.value,
            requested_status=target.value,
        )


async def generate_next_order_number(db: AsyncSession) -> str:
    """Generate sequential ORD-YYYY-NNNN order number."""
    try:
        res = await db.execute(text("SELECT generate_order_number()"))
        val = res.scalar_one_or_none()
        if val:
            return str(val)
    except Exception:
        pass
    year_part = datetime.now(timezone.utc).strftime("%Y")
    cnt = (
        await db.execute(
            select(func.count(Order.id)).where(Order.order_number.like(f"ORD-{year_part}-%"))
        )
    ).scalar_one()
    return f"ORD-{year_part}-{1001 + cnt:04d}"


async def _load_user_cart_and_items(db: AsyncSession, user: User) -> tuple[Cart, list[CartItem]]:
    res = await db.execute(
        select(Cart)
        .options(
            selectinload(Cart.coupon),
            selectinload(Cart.items).selectinload(CartItem.product).selectinload(Product.brand),
            selectinload(Cart.items).selectinload(CartItem.product).selectinload(Product.category),
            selectinload(Cart.items).selectinload(CartItem.product).selectinload(Product.images),
        )
        .where(Cart.user_id == user.id)
    )
    cart = res.scalar_one_or_none()
    if cart is None or not cart.items:
        raise ValidationError(message="Your shopping cart is empty")

    active_items = [
        i for i in cart.items if i.product and i.product.deleted_at is None and i.product.is_active
    ]
    if not active_items:
        raise ValidationError(message="No active items available in cart")
    return cart, active_items


async def _get_user_address(db: AsyncSession, user: User, address_id: str) -> Address:
    uid = try_parse_uuid(address_id)
    if not uid:
        raise NotFoundError(message="Address not found", resource_type="address")
    res = await db.execute(
        select(Address).where(
            Address.id == uid, Address.user_id == user.id, Address.deleted_at.is_(None)
        )
    )
    addr = res.scalar_one_or_none()
    if addr is None:
        raise NotFoundError(message="Address not found", resource_type="address")
    return addr


def serialize_order_summary(order: Order) -> dict[str, Any]:
    ship_addr = next((a for a in order.addresses if a.type == "shipping"), None)
    return {
        "id": str(order.id),
        "order_number": order.order_number,
        "status": order.status.value,
        "payment_method": order.payment_method.value,
        "payment_status": order.payment_status.value,
        "subtotal": float(order.subtotal),
        "discount": float(order.discount_amount),
        "shipping": float(order.shipping_amount),
        "tax": float(order.tax_amount),
        "total": float(order.total_amount),
        "items_count": sum(i.quantity for i in order.items),
        "shipping_address": (
            {
                "id": str(ship_addr.id),
                "name": ship_addr.name,
                "phone": ship_addr.phone,
                "address_line_1": ship_addr.address_line_1,
                "address_line_2": ship_addr.address_line_2,
                "city": ship_addr.city,
                "state": ship_addr.state,
                "pincode": ship_addr.pincode,
            }
            if ship_addr
            else None
        ),
        "tracking_number": order.tracking_number,
        "courier_name": order.courier_name,
        "estimated_delivery_date": (
            order.estimated_delivery_date.isoformat() if order.estimated_delivery_date else None
        ),
        "created_at": order.created_at,
        "timeline": [
            {
                "id": str(t.id),
                "status": t.status.value,
                "title": t.title,
                "description": t.description,
                "timestamp": t.created_at,
                "completed": True,
            }
            for t in (order.timeline or [])
        ],
    }


def serialize_order_detail(order: Order) -> dict[str, Any]:
    data = serialize_order_summary(order)
    bill_addr = next((a for a in order.addresses if a.type == "billing"), None)
    data.update(
        {
            "coupon_code": order.coupon_code,
            "coupon_discount": float(order.coupon_discount),
            "delivery_method": order.delivery_method,
            "delivered_at": order.actual_delivery_date,
            "updated_at": order.updated_at,
            "cancellation_reason": order.cancellation_reason,
            "cancellation_detail": order.cancellation_detail,
            "notes": order.notes,
            "items": [
                {
                    "id": str(i.id),
                    "product_id": str(i.product_id),
                    "product_name": i.product_name,
                    "product_sku": i.product_sku,
                    "product_image": i.product_image_url,
                    "brand_name": i.brand_name,
                    "category_name": i.category_name,
                    "quantity": i.quantity,
                    "price": float(i.unit_price),
                    "original_price": float(i.original_price),
                    "total": float(i.total_price),
                    "is_returned": i.is_returned,
                    "returned_quantity": i.returned_quantity,
                }
                for i in order.items
            ],
            "billing_address": (
                {
                    "id": str(bill_addr.id),
                    "name": bill_addr.name,
                    "phone": bill_addr.phone,
                    "address_line_1": bill_addr.address_line_1,
                    "address_line_2": bill_addr.address_line_2,
                    "city": bill_addr.city,
                    "state": bill_addr.state,
                    "pincode": bill_addr.pincode,
                }
                if bill_addr
                else data.get("shipping_address")
            ),
        }
    )
    return data


async def validate_checkout(
    db: AsyncSession,
    *,
    user: User,
    address_id: str,
    coupon_code: Optional[str],
    delivery_method: str,
    payment_method: PaymentMethod,
) -> dict[str, Any]:
    addr = await _get_user_address(db, user, address_id)
    serv = await check_pincode_serviceability(db, addr.pincode)
    if not serv["serviceable"]:
        raise AddressNotServiceableError()
    if payment_method == PaymentMethod.COD and not serv.get("cod_available", True):
        raise ValidationError(message="Cash on Delivery is not available for this PIN code")

    cart, active_items = await _load_user_cart_and_items(db, user)
    subtotal = Decimal("0.00")
    for item in active_items:
        if item.product.stock_quantity < item.quantity:
            raise InsufficientStockError(
                message=f"Insufficient stock for {item.product.name}",
                product_id=str(item.product_id),
                requested=item.quantity,
                available=item.product.stock_quantity,
            )
        subtotal += Decimal(item.product.price) * item.quantity

    effective_coupon = coupon_code or (cart.coupon.code if cart.coupon else None)
    if effective_coupon:
        await validate_and_compute_coupon_discount(
            db,
            code=effective_coupon,
            subtotal=subtotal,
            items=active_items,
            user_id=user.id,
            raise_on_invalid=True,
        )

    reservations = await reserve_stock_for_reference(
        db,
        items=[(i.product_id, i.quantity) for i in active_items],
        reference_type="cart",
        reference_id=cart.id,
        performed_by=user.id,
    )
    eta_days = 2 if delivery_method == "express" else int(serv.get("delivery_days", 4))
    eta_date = (datetime.now(timezone.utc) + timedelta(days=eta_days)).date()

    return {
        "valid": True,
        "address": {
            "id": str(addr.id),
            "name": addr.name,
            "city": addr.city,
            "state": addr.state,
            "pincode": addr.pincode,
        },
        "delivery_serviceable": True,
        "estimated_delivery_date": eta_date.isoformat(),
        "inventory_reserved": True,
        "reservation_expires_at": reservations[0].expires_at if reservations else None,
    }


async def calculate_checkout_totals(
    db: AsyncSession,
    *,
    user: User,
    address_id: Optional[str],
    coupon_code: Optional[str],
    delivery_method: str,
) -> dict[str, Any]:
    cart, active_items = await _load_user_cart_and_items(db, user)
    subtotal = sum(
        (Decimal(i.product.price) * i.quantity for i in active_items), Decimal("0.00")
    )

    shipping_override: Optional[Decimal] = None
    if address_id and delivery_method == "standard":
        addr = await _get_user_address(db, user, address_id)
        serv = await check_pincode_serviceability(db, addr.pincode)
        if serv.get("shipping_cost") is not None:
            shipping_override = Decimal(str(serv["shipping_cost"]))

    effective_coupon = coupon_code or (cart.coupon.code if cart.coupon else None)
    coupon_obj = None
    discount = Decimal("0.00")
    if effective_coupon:
        coupon_obj, discount = await validate_and_compute_coupon_discount(
            db,
            code=effective_coupon,
            subtotal=subtotal,
            items=active_items,
            user_id=user.id,
            raise_on_invalid=True,
        )

    totals = compute_shipping_and_totals(
        subtotal=subtotal,
        discount=discount,
        delivery_method=delivery_method,
        shipping_cost_override=shipping_override,
    )
    taxable = max(Decimal("0.00"), totals["subtotal"] - totals["discount"])

    return {
        "subtotal": float(totals["subtotal"]),
        "discount": float(totals["discount"]),
        "shipping": float(totals["shipping"]),
        "tax": float(totals["tax"]),
        "total": float(totals["total"]),
        "item_count": sum(i.quantity for i in active_items),
        "breakdown": {
            "items": [
                {
                    "product_id": str(i.product_id),
                    "name": i.product.name,
                    "quantity": i.quantity,
                    "price": float(i.product.price),
                    "total": float(round_money(Decimal(i.product.price) * i.quantity)),
                }
                for i in active_items
            ],
            "coupon": (
                {
                    "code": coupon_obj.code,
                    "type": coupon_obj.type.value,
                    "value": float(coupon_obj.value),
                    "discount": float(totals["discount"]),
                }
                if coupon_obj
                else None
            ),
            "shipping": {"method": delivery_method, "cost": float(totals["shipping"])},
            "tax": {"rate": 18.0, "taxable_amount": float(taxable), "amount": float(totals["tax"])},
        },
    }


async def place_order_idempotent(
    db: AsyncSession,
    *,
    user: User,
    idempotency_key: str,
    payload_dict: dict[str, Any],
    request: Request,
) -> tuple[dict[str, Any], int]:
    """Create order idempotently with stock locking, snapshots, payment, and notifications."""
    req_hash = hashlib.sha256(
        json.dumps(payload_dict, sort_keys=True, default=str).encode()
    ).hexdigest()
    now = datetime.now(timezone.utc)

    existing_idem = (
        await db.execute(
            select(IdempotencyKey).where(IdempotencyKey.key == idempotency_key)
        )
    ).scalar_one_or_none()
    if existing_idem is not None and existing_idem.expires_at > now:
        if existing_idem.user_id != user.id or existing_idem.request_hash != req_hash:
            raise IdempotencyKeyError()
        if existing_idem.response_body is not None:
            return existing_idem.response_body, existing_idem.response_status or 201

    shipping_addr = await _get_user_address(db, user, payload_dict["address_id"])
    billing_addr = (
        await _get_user_address(db, user, payload_dict["billing_address_id"])
        if payload_dict.get("billing_address_id")
        else shipping_addr
    )

    serv = await check_pincode_serviceability(db, shipping_addr.pincode)
    if not serv["serviceable"]:
        raise AddressNotServiceableError()

    payment_method = PaymentMethod(payload_dict["payment_method"])
    delivery_method = payload_dict.get("delivery_method", "standard")
    if payment_method == PaymentMethod.COD and not serv.get("cod_available", True):
        raise ValidationError(message="Cash on Delivery is not available for this PIN code")

    cart, active_items = await _load_user_cart_and_items(db, user)

    # Release any temporary cart reservation first so final order reservation locks exact items cleanly
    await release_reservations_for_reference(
        db, reference_type="cart", reference_id=cart.id, reason="converted_to_order", performed_by=user.id
    )

    subtotal = sum(
        (Decimal(i.product.price) * i.quantity for i in active_items), Decimal("0.00")
    )
    effective_coupon = payload_dict.get("coupon_code") or (
        cart.coupon.code if cart.coupon else None
    )
    coupon_obj = None
    discount = Decimal("0.00")
    if effective_coupon:
        coupon_obj, discount = await validate_and_compute_coupon_discount(
            db,
            code=effective_coupon,
            subtotal=subtotal,
            items=active_items,
            user_id=user.id,
            raise_on_invalid=True,
        )

    totals = compute_shipping_and_totals(
        subtotal=subtotal,
        discount=discount,
        delivery_method=delivery_method,
    )

    order_number = await generate_next_order_number(db)
    eta_days = 2 if delivery_method == "express" else int(serv.get("delivery_days", 4))
    eta_date = (now + timedelta(days=eta_days)).date()

    initial_status = (
        OrderStatus.CONFIRMED if payment_method == PaymentMethod.COD else OrderStatus.PENDING
    )

    order = Order(
        order_number=order_number,
        user_id=user.id,
        status=initial_status,
        payment_method=payment_method,
        payment_status=PaymentStatus.PENDING,
        subtotal=totals["subtotal"],
        discount_amount=totals["discount"],
        shipping_amount=totals["shipping"],
        tax_amount=totals["tax"],
        total_amount=totals["total"],
        currency="INR",
        coupon_id=coupon_obj.id if coupon_obj else None,
        coupon_code=coupon_obj.code if coupon_obj else None,
        coupon_discount=totals["discount"],
        delivery_method=delivery_method,
        estimated_delivery_date=eta_date,
        notes=payload_dict.get("notes"),
        idempotency_key=idempotency_key,
    )
    db.add(order)
    await db.flush()

    # Reserve and immediately fulfill stock for confirmed COD (or reserve for pending online)
    await reserve_stock_for_reference(
        db,
        items=[(i.product_id, i.quantity) for i in active_items],
        reference_type="order",
        reference_id=order.id,
        performed_by=user.id,
    )
    if initial_status == OrderStatus.CONFIRMED:
        await fulfill_reservations_for_reference(
            db, reference_type="order", reference_id=order.id, performed_by=user.id
        )

    for ci in active_items:
        p = ci.product
        line_total = round_money(Decimal(p.price) * ci.quantity)
        img_url = p.images[0].url if p.images else None
        db.add(
            OrderItem(
                order_id=order.id,
                product_id=p.id,
                product_name=p.name,
                product_sku=p.sku,
                product_image_url=img_url,
                brand_name=p.brand.name if p.brand else "",
                category_name=p.category.name if p.category else "",
                quantity=ci.quantity,
                unit_price=p.price,
                original_price=p.original_price,
                discount_percentage=p.discount_percentage or Decimal("0.00"),
                tax_rate=p.tax_rate,
                total_price=line_total,
            )
        )
        p.purchase_count += ci.quantity

    for addr_type, addr_obj in [("shipping", shipping_addr), ("billing", billing_addr)]:
        db.add(
            OrderAddress(
                order_id=order.id,
                type=addr_type,
                name=addr_obj.name,
                phone=addr_obj.phone,
                address_line_1=addr_obj.address_line_1,
                address_line_2=addr_obj.address_line_2,
                landmark=addr_obj.landmark,
                city=addr_obj.city,
                district=addr_obj.district,
                state=addr_obj.state,
                country=addr_obj.country,
                pincode=addr_obj.pincode,
                latitude=addr_obj.latitude,
                longitude=addr_obj.longitude,
                delivery_instructions=addr_obj.delivery_instructions,
            )
        )

    db.add(
        OrderStatusHistory(
            order_id=order.id,
            status=OrderStatus.PENDING,
            title="Order Placed",
            description="Order received at MOTOPARTS",
            performed_by=user.id,
        )
    )
    if initial_status == OrderStatus.CONFIRMED:
        db.add(
            OrderStatusHistory(
                order_id=order.id,
                status=OrderStatus.CONFIRMED,
                title="Order Confirmed",
                description="Stock confirmed and order scheduled for packing",
                performed_by=user.id,
            )
        )

    payment = Payment(
        order_id=order.id,
        payment_method=payment_method,
        status=PaymentStatus.PENDING,
        amount=totals["total"],
        collected_amount=Decimal("0.00"),
        currency="INR",
    )
    db.add(payment)
    await db.flush()
    db.add(
        PaymentTransaction(
            payment_id=payment.id,
            type="authorization",
            amount=totals["total"],
            status="pending",
            notes=f"Initiated {payment_method.value} payment",
            processed_by=user.id,
        )
    )

    if coupon_obj is not None:
        coupon_obj.used_count += 1
        db.add(
            CouponUsage(
                coupon_id=coupon_obj.id,
                user_id=user.id,
                order_id=order.id,
                discount_amount=totals["discount"],
            )
        )

    cp = (
        await db.execute(select(CustomerProfile).where(CustomerProfile.user_id == user.id))
    ).scalar_one_or_none()
    if cp is not None:
        cp.total_orders += 1
        cp.total_spent += totals["total"]

    for ci in active_items:
        await db.delete(ci)
    cart.coupon_id = None

    db.add(
        Notification(
            user_id=user.id,
            type=NotificationType.ORDER,
            title=f"Order {order.order_number} Placed",
            message=f"Your order for INR {order.total_amount} has been {order.status.value}.",
            link_url=f"/account/orders/{order.id}",
            metadata_json={"order_id": str(order.id), "order_number": order.order_number},
        )
    )
    db.add(
        OutboxEvent(
            event_type="order.created",
            aggregate_type="order",
            aggregate_id=order.id,
            payload={
                "order_id": str(order.id),
                "order_number": order.order_number,
                "user_id": str(user.id),
                "total": float(order.total_amount),
            },
        )
    )

    await send_email(
        db,
        to_email=user.email,
        to_name=user.name,
        subject=f"Order Confirmed: {order.order_number}",
        template_name="order_confirmation",
        variables={
            "order_number": order.order_number,
            "customer_name": user.name or "Rider",
            "total_amount": f"{order.total_amount:.2f}",
            "payment_method": order.payment_method.value,
            "estimated_delivery_date": eta_date.isoformat(),
        },
    )

    response_data = {
        "id": str(order.id),
        "order_number": order.order_number,
        "status": order.status.value,
        "payment_method": order.payment_method.value,
        "payment_status": order.payment_status.value,
        "subtotal": float(order.subtotal),
        "discount": float(order.discount_amount),
        "shipping": float(order.shipping_amount),
        "tax": float(order.tax_amount),
        "total": float(order.total_amount),
        "estimated_delivery_date": eta_date.isoformat(),
        "created_at": order.created_at.isoformat() if order.created_at else now.isoformat(),
    }

    db.add(
        IdempotencyKey(
            key=idempotency_key,
            user_id=user.id,
            request_method=request.method,
            request_path=request.url.path,
            request_hash=req_hash,
            request_body=payload_dict,
            response_status=201,
            response_body=response_data,
            expires_at=now + timedelta(hours=24),
        )
    )
    await db.flush()
    return response_data, 201


async def get_customer_order(
    db: AsyncSession, order_id: str, user: Optional[User] = None
) -> Order:
    uid = try_parse_uuid(order_id)
    stmt = (
        select(Order)
        .execution_options(populate_existing=True)
        .options(
            selectinload(Order.items),
            selectinload(Order.addresses),
            selectinload(Order.timeline),
            selectinload(Order.payment),
        )
        .where(Order.deleted_at.is_(None))
    )
    stmt = stmt.where(Order.id == uid if uid else Order.order_number == order_id)
    if user is not None:
        stmt = stmt.where(Order.user_id == user.id)
    order = (await db.execute(stmt)).scalar_one_or_none()
    if order is None:
        raise NotFoundError(message="Order not found", resource_type="order")
    return order


async def cancel_customer_order(
    db: AsyncSession,
    *,
    order: Order,
    user: User,
    reason: str,
    reason_detail: Optional[str] = None,
) -> Order:
    if order.status not in CANCELLABLE_STATUSES:
        raise OrderNotCancellableError(
            message=f"Order in '{order.status.value}' status cannot be cancelled",
            status=order.status.value,
        )

    assert_order_transition(order.status, OrderStatus.CANCELLED)
    now = datetime.now(timezone.utc)
    order.status = OrderStatus.CANCELLED
    order.cancellation_reason = reason
    order.cancellation_detail = reason_detail
    order.cancelled_at = now
    order.cancelled_by = user.id

    # Release any active reservations, or restore fulfilled stock back into inventory
    released = await release_reservations_for_reference(
        db, reference_type="order", reference_id=order.id, reason="cancelled", performed_by=user.id
    )
    if released == 0:
        from app.models.enums import InventoryTransactionType
        from app.services.inventory_service import adjust_inventory_admin

        for item in order.items:
            await adjust_inventory_admin(
                db,
                product_id=item.product_id,
                quantity_change=item.quantity,
                tx_type=InventoryTransactionType.RETURN,
                notes=f"Restored stock on order cancellation {order.order_number}",
                performed_by=user.id,
            )

    if order.payment and order.payment.status == PaymentStatus.PENDING:
        order.payment.status = PaymentStatus.CANCELLED
        order.payment_status = PaymentStatus.CANCELLED

    db.add(
        OrderStatusHistory(
            order_id=order.id,
            status=OrderStatus.CANCELLED,
            title="Order Cancelled",
            description=reason_detail or reason,
            performed_by=user.id,
        )
    )
    await db.flush()
    return await get_customer_order(db, str(order.id), user=user)
