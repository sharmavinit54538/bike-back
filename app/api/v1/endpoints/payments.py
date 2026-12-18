"""
COD & Payment status/confirmation/history endpoints (/api/v1/payments).
"""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.core.permissions import (
    require_any_user,
    require_customer,
    require_delivery,
    validate_resource_ownership,
)
from app.database.session import get_db
from app.models.delivery import DeliveryAssignment
from app.models.enums import PaymentMethod, PaymentStatus
from app.models.order import Order, Payment, PaymentTransaction
from app.models.user import User
from app.schemas.common import build_pagination_meta, ok_response
from app.schemas.order import CODConfirmRequest, CODInitiateRequest
from app.utils.helpers import round_money, try_parse_uuid

router = APIRouter(prefix="/payments", tags=["Payments (COD)"])


@router.post("/cod/initiate")
async def initiate_cod_payment(
    payload: CODInitiateRequest,
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    oid = try_parse_uuid(payload.order_id)
    if not oid:
        raise NotFoundError(message="Order not found", resource_type="order")
    order = (
        await db.execute(select(Order).where(Order.id == oid, Order.user_id == current_user.id))
    ).scalar_one_or_none()
    if order is None:
        raise NotFoundError(message="Order not found", resource_type="order")
    pay = (await db.execute(select(Payment).where(Payment.order_id == order.id))).scalar_one_or_none()
    if pay is None:
        pay = Payment(
            order_id=order.id,
            payment_method=PaymentMethod.COD,
            status=PaymentStatus.PENDING,
            amount=order.total_amount,
        )
        db.add(pay)
        await db.flush()
    return ok_response(
        data={
            "id": str(pay.id),
            "order_id": str(order.id),
            "method": pay.payment_method.value,
            "status": pay.status.value,
            "amount": float(pay.amount),
        },
        message="COD payment initiated",
        request=request,
    )


@router.get("/history")
async def list_payment_history(
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    status: Optional[PaymentStatus] = Query(default=None),
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(Payment, Order.order_number)
        .join(Order, Payment.order_id == Order.id)
        .where(Order.user_id == current_user.id, Order.deleted_at.is_(None))
    )
    if status:
        stmt = stmt.where(Payment.status == status)

    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    res = await db.execute(
        stmt.order_by(Payment.created_at.desc()).offset((page - 1) * limit).limit(limit)
    )
    items = [
        {
            "id": str(pay.id),
            "order_id": str(pay.order_id),
            "order_number": order_num,
            "method": pay.payment_method.value,
            "status": pay.status.value,
            "amount": float(pay.amount),
            "collected_amount": float(pay.collected_amount),
            "refunded_amount": float(pay.refunded_amount),
            "paid_at": pay.paid_at,
            "created_at": pay.created_at,
        }
        for pay, order_num in res.all()
    ]
    return ok_response(
        data=items,
        message="Payment history retrieved",
        meta=build_pagination_meta(page, limit, total),
        request=request,
    )


@router.get("/{order_id}")
async def get_payment_status(
    order_id: str,
    request: Request,
    current_user: User = Depends(require_any_user),
    db: AsyncSession = Depends(get_db),
):
    oid = try_parse_uuid(order_id)
    if not oid:
        raise NotFoundError(message="Payment not found", resource_type="payment")
    order = (
        await db.execute(select(Order).where(Order.id == oid, Order.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if order is None:
        raise NotFoundError(message="Order not found", resource_type="order")

    await validate_resource_ownership(order.user_id, current_user, allow_admin=True)
    pay = (await db.execute(select(Payment).where(Payment.order_id == order.id))).scalar_one_or_none()
    if pay is None:
        raise NotFoundError(message="Payment record not found", resource_type="payment")

    return ok_response(
        data={
            "id": str(pay.id),
            "order_id": str(pay.order_id),
            "method": pay.payment_method.value,
            "status": pay.status.value,
            "amount": float(pay.amount),
            "collected_amount": float(pay.collected_amount),
            "created_at": pay.created_at,
            "paid_at": pay.paid_at,
        },
        message="Payment status retrieved",
        request=request,
    )


@router.post("/{order_id}/cod/confirm")
async def confirm_cod_collection(
    order_id: str,
    payload: CODConfirmRequest,
    request: Request,
    current_user: User = Depends(require_delivery),
    db: AsyncSession = Depends(get_db),
):
    oid = try_parse_uuid(order_id)
    if not oid:
        raise NotFoundError(message="Order not found", resource_type="order")

    assignment = (
        await db.execute(
            select(DeliveryAssignment).where(
                DeliveryAssignment.order_id == oid,
                DeliveryAssignment.delivery_user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if assignment is None:
        raise NotFoundError(message="Delivery assignment not found for this order")

    order = (await db.execute(select(Order).where(Order.id == oid))).scalar_one_or_none()
    if order is None:
        raise NotFoundError(message="Order not found", resource_type="order")

    pay = (await db.execute(select(Payment).where(Payment.order_id == order.id))).scalar_one_or_none()
    if pay is None:
        raise NotFoundError(message="Payment record not found")

    collected = round_money(payload.collected_amount)
    if collected < Decimal(order.total_amount):
        raise ValidationError(
            message=f"Collected amount (INR {collected}) is less than order total (INR {order.total_amount})"
        )

    now = datetime.now(timezone.utc)
    pay.status = PaymentStatus.PAID
    pay.collected_amount = collected
    pay.paid_at = now
    order.payment_status = PaymentStatus.PAID

    db.add(
        PaymentTransaction(
            payment_id=pay.id,
            type="cod_collection",
            amount=collected,
            status="success",
            notes=payload.notes or "COD cash collected by delivery partner",
            processed_by=current_user.id,
        )
    )
    await db.flush()
    return ok_response(
        data={
            "id": str(pay.id),
            "status": pay.status.value,
            "collected_amount": float(pay.collected_amount),
            "paid_at": pay.paid_at,
        },
        message="COD collection confirmed",
        request=request,
    )
