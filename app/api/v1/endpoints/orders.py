"""
Checkout and customer order endpoints (/api/v1/checkout and /api/v1/orders).
"""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ValidationError
from app.core.permissions import require_customer
from app.database.session import get_db
from app.models.enums import OrderStatus
from app.models.order import Order, OrderItem
from app.models.user import User
from app.schemas.common import build_pagination_meta, ok_response
from app.schemas.order import (
    CancelOrderRequest,
    CheckoutCalculateRequest,
    CheckoutValidateRequest,
    CreateOrderRequest,
)
from app.services import order_service
from app.services.invoice_service import generate_order_invoice_pdf

router = APIRouter(tags=["Checkout & Orders"])


@router.post("/checkout/validate")
async def validate_checkout(
    payload: CheckoutValidateRequest,
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    data = await order_service.validate_checkout(
        db,
        user=current_user,
        address_id=payload.address_id,
        coupon_code=payload.coupon_code,
        delivery_method=payload.delivery_method,
        payment_method=payload.payment_method,
    )
    return ok_response(data=data, message="Checkout validation passed", request=request)


@router.post("/checkout/calculate")
async def calculate_checkout(
    payload: CheckoutCalculateRequest,
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    data = await order_service.calculate_checkout_totals(
        db,
        user=current_user,
        address_id=payload.address_id,
        coupon_code=payload.coupon_code,
        delivery_method=payload.delivery_method,
    )
    return ok_response(data=data, message="Totals calculated", request=request)


@router.post("/orders", status_code=201)
async def create_order(
    payload: CreateOrderRequest,
    request: Request,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    if not idempotency_key or not idempotency_key.strip():
        raise ValidationError(message="Idempotency-Key header is required")

    data, status_code = await order_service.place_order_idempotent(
        db,
        user=current_user,
        idempotency_key=idempotency_key.strip(),
        payload_dict=payload.model_dump(mode="json"),
        request=request,
    )
    return ok_response(data=data, message="Order placed successfully", request=request)


@router.get("/orders")
async def list_orders(
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=10, ge=1, le=100),
    status: Optional[OrderStatus] = Query(default=None),
    date_from: Optional[datetime] = Query(default=None),
    date_to: Optional[datetime] = Query(default=None),
    search: Optional[str] = Query(default=None),
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(Order)
        .options(
            selectinload(Order.items),
            selectinload(Order.addresses),
            selectinload(Order.timeline),
        )
        .where(Order.user_id == current_user.id, Order.deleted_at.is_(None))
    )
    if status:
        stmt = stmt.where(Order.status == status)
    if date_from:
        stmt = stmt.where(Order.created_at >= date_from)
    if date_to:
        stmt = stmt.where(Order.created_at <= date_to)
    if search:
        term = f"%{search.strip()}%"
        prod_order_subq = select(OrderItem.order_id).where(OrderItem.product_name.ilike(term))
        stmt = stmt.where(
            or_(Order.order_number.ilike(term), Order.id.in_(prod_order_subq))
        )

    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    res = await db.execute(
        stmt.order_by(Order.created_at.desc()).offset((page - 1) * limit).limit(limit)
    )
    items = [order_service.serialize_order_summary(o) for o in res.scalars().all()]
    return ok_response(
        data=items,
        message="Orders retrieved",
        meta=build_pagination_meta(page, limit, total),
        request=request,
    )


@router.get("/orders/{order_id}")
async def get_order(
    order_id: str,
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    order = await order_service.get_customer_order(db, order_id, user=current_user)
    return ok_response(
        data=order_service.serialize_order_detail(order),
        message="Order retrieved",
        request=request,
    )


@router.post("/orders/{order_id}/cancel")
async def cancel_order(
    order_id: str,
    payload: CancelOrderRequest,
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    order = await order_service.get_customer_order(db, order_id, user=current_user)
    updated = await order_service.cancel_customer_order(
        db,
        order=order,
        user=current_user,
        reason=payload.reason,
        reason_detail=payload.reason_detail,
    )
    return ok_response(
        data=order_service.serialize_order_detail(updated),
        message="Order cancelled",
        request=request,
    )


@router.get("/orders/{order_id}/tracking")
async def get_order_tracking(
    order_id: str,
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    order = await order_service.get_customer_order(db, order_id, user=current_user)
    return ok_response(
        data={
            "order_id": str(order.id),
            "order_number": order.order_number,
            "status": order.status.value,
            "tracking_number": order.tracking_number,
            "courier_name": order.courier_name,
            "estimated_delivery_date": (
                order.estimated_delivery_date.isoformat() if order.estimated_delivery_date else None
            ),
            "delivered_at": order.actual_delivery_date,
            "timeline": [
                {
                    "id": str(t.id),
                    "status": t.status.value,
                    "title": t.title,
                    "description": t.description,
                    "timestamp": t.created_at,
                    "completed": True,
                }
                for t in order.timeline
            ],
        },
        message="Tracking info retrieved",
        request=request,
    )


@router.get("/orders/{order_id}/invoice")
async def download_order_invoice(
    order_id: str,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    order = await order_service.get_customer_order(db, order_id, user=current_user)
    pdf_bytes = generate_order_invoice_pdf(order)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{order.order_number}.pdf"'},
    )
