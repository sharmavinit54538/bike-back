"""
Returns & Refunds customer and admin endpoints (/api/v1/returns & /api/v1/admin/returns|refunds).
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.constants import RETURN_WINDOW_DAYS
from app.core.exceptions import (
    NotFoundError,
    RefundAlreadyProcessedError,
    ReturnNotEligibleError,
    ValidationError,
)
from app.core.permissions import (
    require_admin,
    require_any_user,
    require_customer,
    validate_resource_ownership,
)
from app.database.session import get_db
from app.models.content_system import Notification
from app.models.enums import (
    NotificationType,
    OrderStatus,
    PaymentStatus,
    RefundStatus,
    ReturnStatus,
)
from app.models.order import Order, OrderItem, OrderStatusHistory, Payment, PaymentTransaction
from app.models.returns_reviews import Refund, ReturnItem, ReturnRequest
from app.models.user import User
from app.schemas.common import build_pagination_meta, ok_response
from app.schemas.returns_reviews import (
    ApproveReturnRequest,
    CreateReturnRequest,
    ProcessRefundRequest,
    RejectReturnRequest,
    SchedulePickupRequest,
)
from app.services.inventory_service import restore_stock_on_return
from app.utils.helpers import round_money, try_parse_uuid

router = APIRouter(tags=["Returns & Refunds"])


async def _next_number(db: AsyncSession, fn_name: str, prefix: str, model_cls: Any, col_name: str) -> str:
    try:
        val = (await db.execute(text(f"SELECT {fn_name}()"))).scalar_one_or_none()
        if val:
            return str(val)
    except Exception:
        pass
    year_part = datetime.now(timezone.utc).strftime("%Y")
    cnt = (await db.execute(select(func.count(model_cls.id)))).scalar_one()
    return f"{prefix}-{year_part}-{1001 + cnt:04d}"


def _serialize_return(ret: ReturnRequest) -> dict[str, Any]:
    return {
        "id": str(ret.id),
        "return_number": ret.return_number,
        "order_id": str(ret.order_id),
        "user_id": str(ret.user_id),
        "status": ret.status.value,
        "reason": ret.reason.value,
        "reason_detail": ret.reason_detail,
        "images": ret.images or [],
        "preferred_pickup_date": (
            ret.preferred_pickup_date.isoformat() if ret.preferred_pickup_date else None
        ),
        "pickup_scheduled_at": ret.pickup_scheduled_at,
        "picked_up_at": ret.picked_up_at,
        "rejection_reason": ret.rejection_reason,
        "items": [
            {
                "id": str(ri.id),
                "order_item_id": str(ri.order_item_id),
                "product_id": str(ri.product_id),
                "quantity": ri.quantity,
                "reason": ri.reason.value,
                "reason_detail": ri.reason_detail,
                "refund_amount": float(ri.refund_amount),
                "restock_eligible": ri.restock_eligible,
            }
            for ri in (ret.items or [])
        ],
        "refund": (
            {
                "id": str(ret.refund.id),
                "refund_number": ret.refund.refund_number,
                "status": ret.refund.status.value,
                "amount": float(ret.refund.amount),
                "processed_at": ret.refund.processed_at,
            }
            if ret.refund
            else None
        ),
        "created_at": ret.created_at,
        "updated_at": ret.updated_at,
    }


@router.post("/returns", status_code=201)
async def create_return_request(
    payload: CreateReturnRequest,
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    oid = try_parse_uuid(payload.order_id)
    if not oid:
        raise NotFoundError(message="Order not found", resource_type="order")

    order = (
        await db.execute(
            select(Order)
            .options(selectinload(Order.items).selectinload(OrderItem.product))
            .where(Order.id == oid, Order.user_id == current_user.id, Order.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if order is None:
        raise NotFoundError(message="Order not found", resource_type="order")

    if order.status != OrderStatus.DELIVERED:
        raise ReturnNotEligibleError(message="Only delivered orders are eligible for return")

    delivered_at = order.actual_delivery_date or order.updated_at
    if (datetime.now(timezone.utc) - delivered_at) > timedelta(days=RETURN_WINDOW_DAYS):
        raise ReturnNotEligibleError(
            message=f"Return window of {RETURN_WINDOW_DAYS} days has expired"
        )

    order_items_map = {str(oi.id): oi for oi in order.items}
    return_items: list[ReturnItem] = []
    primary_reason = payload.items[0].reason
    primary_detail = payload.items[0].reason_detail

    for req_item in payload.items:
        oi = order_items_map.get(req_item.order_item_id)
        if oi is None:
            raise ValidationError(message=f"Order item '{req_item.order_item_id}' not found in order")
        if oi.product and not oi.product.return_eligible:
            raise ReturnNotEligibleError(message=f"Product '{oi.product_name}' is non-returnable")
        remaining_qty = oi.quantity - oi.returned_quantity
        if req_item.quantity > remaining_qty:
            raise ReturnNotEligibleError(
                message=f"Only {remaining_qty} unit(s) of '{oi.product_name}' available for return"
            )
        refund_amt = round_money(Decimal(oi.unit_price) * req_item.quantity)
        oi.returned_quantity += req_item.quantity
        if oi.returned_quantity >= oi.quantity:
            oi.is_returned = True
        return_items.append(
            ReturnItem(
                order_item_id=oi.id,
                product_id=oi.product_id,
                quantity=req_item.quantity,
                reason=req_item.reason,
                reason_detail=req_item.reason_detail,
                refund_amount=refund_amt,
                restock_eligible=True,
            )
        )

    ret_num = await _next_number(db, "generate_return_number", "RET", ReturnRequest, "return_number")
    ret = ReturnRequest(
        return_number=ret_num,
        order_id=order.id,
        user_id=current_user.id,
        status=ReturnStatus.REQUESTED,
        reason=primary_reason,
        reason_detail=primary_detail,
        images=payload.images or None,
        preferred_pickup_date=payload.preferred_pickup_date,
        items=return_items,
    )
    db.add(ret)
    order.status = OrderStatus.RETURN_REQUESTED
    db.add(
        OrderStatusHistory(
            order_id=order.id,
            status=OrderStatus.RETURN_REQUESTED,
            title="Return Requested",
            description=primary_detail or primary_reason.value,
            performed_by=current_user.id,
        )
    )
    await db.flush()
    loaded = (
        await db.execute(
            select(ReturnRequest)
            .execution_options(populate_existing=True)
            .options(selectinload(ReturnRequest.items), selectinload(ReturnRequest.refund))
            .where(ReturnRequest.id == ret.id)
        )
    ).scalar_one()
    return ok_response(
        data=_serialize_return(loaded),
        message="Return request submitted",
        request=request,
    )


@router.get("/returns")
async def list_customer_returns(
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(ReturnRequest)
        .options(selectinload(ReturnRequest.items), selectinload(ReturnRequest.refund))
        .where(ReturnRequest.user_id == current_user.id)
    )
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    res = await db.execute(
        stmt.order_by(ReturnRequest.created_at.desc()).offset((page - 1) * limit).limit(limit)
    )
    return ok_response(
        data=[_serialize_return(r) for r in res.scalars().all()],
        message="Returns retrieved",
        meta=build_pagination_meta(page, limit, total),
        request=request,
    )


@router.get("/returns/{return_id}")
async def get_return_detail(
    return_id: str,
    request: Request,
    current_user: User = Depends(require_any_user),
    db: AsyncSession = Depends(get_db),
):
    rid = try_parse_uuid(return_id)
    if not rid:
        raise NotFoundError(message="Return request not found", resource_type="return")
    ret = (
        await db.execute(
            select(ReturnRequest)
            .options(selectinload(ReturnRequest.items), selectinload(ReturnRequest.refund))
            .where(ReturnRequest.id == rid)
        )
    ).scalar_one_or_none()
    if ret is None:
        raise NotFoundError(message="Return request not found", resource_type="return")
    await validate_resource_ownership(ret.user_id, current_user, allow_admin=True)
    return ok_response(data=_serialize_return(ret), message="Return detail retrieved", request=request)


async def _approve_return_impl(
    db: AsyncSession, return_id: str, payload: ApproveReturnRequest, admin_user: User
) -> ReturnRequest:
    rid = try_parse_uuid(return_id)
    if not rid:
        raise NotFoundError(message="Return request not found", resource_type="return")
    ret = (
        await db.execute(
            select(ReturnRequest)
            .options(selectinload(ReturnRequest.items), selectinload(ReturnRequest.refund))
            .where(ReturnRequest.id == rid)
        )
    ).scalar_one_or_none()
    if ret is None:
        raise NotFoundError(message="Return request not found", resource_type="return")
    if ret.status != ReturnStatus.REQUESTED:
        raise ValidationError(message=f"Return in status '{ret.status.value}' cannot be approved")

    now = datetime.now(timezone.utc)
    ret.status = ReturnStatus.APPROVED
    ret.approved_by = admin_user.id
    ret.approved_at = now
    ret.inspection_notes = payload.notes

    order = (await db.execute(select(Order).where(Order.id == ret.order_id))).scalar_one()
    order.status = OrderStatus.RETURN_APPROVED
    db.add(
        OrderStatusHistory(
            order_id=order.id,
            status=OrderStatus.RETURN_APPROVED,
            title="Return Approved",
            description=payload.notes or "Return request approved for pickup",
            performed_by=admin_user.id,
        )
    )
    db.add(
        Notification(
            user_id=ret.user_id,
            type=NotificationType.RETURN,
            title=f"Return {ret.return_number} Approved",
            message="Your return request has been approved. Pickup will be scheduled shortly.",
            link_url="/account/returns",
        )
    )
    await db.flush()
    await db.refresh(ret)
    return ret


async def _reject_return_impl(
    db: AsyncSession, return_id: str, payload: RejectReturnRequest, admin_user: User
) -> ReturnRequest:
    rid = try_parse_uuid(return_id)
    if not rid:
        raise NotFoundError(message="Return request not found", resource_type="return")
    ret = (
        await db.execute(
            select(ReturnRequest)
            .options(selectinload(ReturnRequest.items), selectinload(ReturnRequest.refund))
            .where(ReturnRequest.id == rid)
        )
    ).scalar_one_or_none()
    if ret is None:
        raise NotFoundError(message="Return request not found", resource_type="return")

    now = datetime.now(timezone.utc)
    ret.status = ReturnStatus.REJECTED
    ret.rejected_by = admin_user.id
    ret.rejected_at = now
    ret.rejection_reason = payload.reason
    ret.inspection_notes = payload.notes

    order = (await db.execute(select(Order).where(Order.id == ret.order_id))).scalar_one()
    order.status = OrderStatus.RETURN_REJECTED
    db.add(
        OrderStatusHistory(
            order_id=order.id,
            status=OrderStatus.RETURN_REJECTED,
            title="Return Rejected",
            description=payload.reason,
            performed_by=admin_user.id,
        )
    )
    await db.flush()
    await db.refresh(ret)
    return ret


@router.post("/admin/returns/{return_id}/approve")
@router.post("/returns/{return_id}/approve")
async def approve_return(
    return_id: str,
    payload: ApproveReturnRequest,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    ret = await _approve_return_impl(db, return_id, payload, current_user)
    return ok_response(data=_serialize_return(ret), message="Return approved", request=request)


@router.post("/admin/returns/{return_id}/reject")
@router.post("/returns/{return_id}/reject")
async def reject_return(
    return_id: str,
    payload: RejectReturnRequest,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    ret = await _reject_return_impl(db, return_id, payload, current_user)
    return ok_response(data=_serialize_return(ret), message="Return rejected", request=request)


@router.post("/admin/returns/{return_id}/pickup")
@router.post("/returns/{return_id}/pickup")
async def schedule_or_complete_return_pickup(
    return_id: str,
    payload: SchedulePickupRequest,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    rid = try_parse_uuid(return_id)
    if not rid:
        raise NotFoundError(message="Return request not found", resource_type="return")
    ret = (
        await db.execute(
            select(ReturnRequest)
            .options(selectinload(ReturnRequest.items), selectinload(ReturnRequest.refund))
            .where(ReturnRequest.id == rid)
        )
    ).scalar_one_or_none()
    if ret is None:
        raise NotFoundError(message="Return request not found", resource_type="return")

    now = datetime.now(timezone.utc)
    order = (await db.execute(select(Order).where(Order.id == ret.order_id))).scalar_one()

    if payload.mark_picked_up:
        ret.status = ReturnStatus.PICKED_UP
        ret.picked_up_at = now
        ret.inspected_by = current_user.id
        ret.inspected_at = now
        ret.inspection_notes = payload.inspection_notes
        order.status = OrderStatus.RETURN_PICKED_UP
        for ri in ret.items:
            ri.restock_eligible = payload.restock_eligible
        db.add(
            OrderStatusHistory(
                order_id=order.id,
                status=OrderStatus.RETURN_PICKED_UP,
                title="Return Picked Up",
                description=payload.inspection_notes or "Return item collected and inspected",
                performed_by=current_user.id,
            )
        )
    else:
        ret.status = ReturnStatus.PICKUP_SCHEDULED
        ret.pickup_scheduled_at = now
    await db.flush()
    await db.refresh(ret)
    return ok_response(data=_serialize_return(ret), message="Return pickup updated", request=request)


@router.post("/admin/refunds/{return_id}/process")
@router.post("/refunds/{return_id}/process")
async def process_refund(
    return_id: str,
    payload: ProcessRefundRequest,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    rid = try_parse_uuid(return_id)
    if not rid:
        raise NotFoundError(message="Return request not found", resource_type="return")
    ret = (
        await db.execute(
            select(ReturnRequest)
            .options(selectinload(ReturnRequest.items), selectinload(ReturnRequest.refund))
            .where(ReturnRequest.id == rid)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if ret is None:
        raise NotFoundError(message="Return request not found", resource_type="return")

    if ret.refund is not None and ret.refund.status == RefundStatus.COMPLETED:
        raise RefundAlreadyProcessedError()

    if ret.status not in {ReturnStatus.APPROVED, ReturnStatus.PICKUP_SCHEDULED, ReturnStatus.PICKED_UP, ReturnStatus.INSPECTION_PENDING}:
        raise ValidationError(message=f"Return in status '{ret.status.value}' is not eligible for refund")

    refund_amount = round_money(sum((Decimal(ri.refund_amount) for ri in ret.items), Decimal("0.00")))
    now = datetime.now(timezone.utc)
    order = (await db.execute(select(Order).where(Order.id == ret.order_id))).scalar_one()
    payment = (await db.execute(select(Payment).where(Payment.order_id == order.id))).scalar_one_or_none()

    # Restore inventory for restock-eligible items not yet restocked
    for ri in ret.items:
        if ri.restock_eligible and ri.restocked_at is None:
            await restore_stock_on_return(
                db,
                product_id=ri.product_id,
                quantity=ri.quantity,
                return_id=ret.id,
                performed_by=current_user.id,
            )
            ri.restocked_at = now

    ref_num = await _next_number(db, "generate_refund_number", "REF", Refund, "refund_number")
    refund = ret.refund or Refund(
        refund_number=ref_num,
        return_id=ret.id,
        order_id=order.id,
        payment_id=payment.id if payment else None,
        amount=refund_amount,
    )
    refund.status = RefundStatus.COMPLETED
    refund.method = payload.method
    refund.processed_by = current_user.id
    refund.processed_at = now
    refund.gateway_reference = payload.gateway_reference
    refund.notes = payload.notes
    db.add(refund)

    if payment is not None:
        payment.refunded_amount = Decimal(payment.refunded_amount) + refund_amount
        if payment.refunded_amount >= Decimal(payment.amount):
            payment.status = PaymentStatus.REFUNDED
            order.payment_status = PaymentStatus.REFUNDED
        else:
            payment.status = PaymentStatus.PARTIALLY_REFUNDED
            order.payment_status = PaymentStatus.PARTIALLY_REFUNDED
        db.add(
            PaymentTransaction(
                payment_id=payment.id,
                type="refund",
                amount=refund_amount,
                status="success",
                gateway_reference=payload.gateway_reference,
                notes=payload.notes or f"Refund {refund.refund_number}",
                processed_by=current_user.id,
            )
        )

    ret.status = ReturnStatus.COMPLETED
    ret.completed_at = now
    order.status = OrderStatus.RETURNED
    db.add(
        OrderStatusHistory(
            order_id=order.id,
            status=OrderStatus.RETURNED,
            title="Returned & Refunded",
            description=f"Refund {refund.refund_number} of INR {refund_amount} processed",
            performed_by=current_user.id,
        )
    )
    db.add(
        Notification(
            user_id=ret.user_id,
            type=NotificationType.PAYMENT,
            title=f"Refund Processed: {refund.refund_number}",
            message=f"INR {refund_amount} has been refunded for return {ret.return_number}.",
            link_url="/account/returns",
        )
    )
    await db.flush()
    return ok_response(
        data={
            "id": str(refund.id),
            "refund_number": refund.refund_number,
            "return_id": str(ret.id),
            "status": refund.status.value,
            "amount": float(refund.amount),
            "processed_at": refund.processed_at,
        },
        message="Refund processed successfully",
        request=request,
    )
