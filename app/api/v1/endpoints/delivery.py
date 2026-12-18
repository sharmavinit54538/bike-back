"""
Delivery partner workflow endpoints (/api/v1/delivery).
"""
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.constants import ALLOWED_IMAGE_TYPES
from app.core.exceptions import (
    DeliveryOTPExpiredError,
    DeliveryOTPInvalidError,
    NotFoundError,
    ValidationError,
)
from app.core.permissions import require_delivery, validate_delivery_assignment
from app.core.security import otp_manager
from app.database.session import get_db
from app.models.content_system import Notification
from app.models.delivery import (
    CashSettlement,
    DeliveryAssignment,
    DeliveryAttempt,
    DeliveryOTP,
    DeliveryProof,
)
from app.models.enums import NotificationType, OrderStatus, PaymentMethod, PaymentStatus
from app.models.order import Order, OrderStatusHistory, Payment, PaymentTransaction
from app.models.user import DeliveryProfile, User
from app.schemas.common import build_pagination_meta, ok_response
from app.schemas.delivery import (
    CompleteDeliveryRequest,
    ConfirmPickupRequest,
    FailedDeliveryRequest,
)
from app.services.email_service import send_email
from app.services.order_service import assert_order_transition
from app.services.storage_service import storage_service
from app.utils.helpers import round_money, try_parse_uuid

router = APIRouter(prefix="/delivery", tags=["Delivery"])


async def _get_owned_assignment(
    db: AsyncSession, order_id: str, delivery_user: User
) -> tuple[DeliveryAssignment, Order]:
    oid = try_parse_uuid(order_id)
    if not oid:
        raise NotFoundError(message="Order not found", resource_type="order")

    res = await db.execute(
        select(DeliveryAssignment)
        .options(
            selectinload(DeliveryAssignment.order).selectinload(Order.items),
            selectinload(DeliveryAssignment.order).selectinload(Order.addresses),
            selectinload(DeliveryAssignment.order).selectinload(Order.user),
            selectinload(DeliveryAssignment.order).selectinload(Order.payment),
        )
        .where(DeliveryAssignment.order_id == oid)
        .order_by(DeliveryAssignment.created_at.desc())
        .limit(1)
    )
    assignment = res.scalar_one_or_none()
    if assignment is None:
        raise NotFoundError(message="Delivery assignment not found", resource_type="delivery_assignment")
    await validate_delivery_assignment(assignment.delivery_user_id, delivery_user)
    return assignment, assignment.order


def _serialize_assignment(a: DeliveryAssignment) -> dict[str, Any]:
    o = a.order
    ship = next((addr for addr in o.addresses if addr.type == "shipping"), None)
    nav_url = None
    if ship and ship.latitude is not None and ship.longitude is not None:
        nav_url = f"https://maps.google.com/?q={ship.latitude},{ship.longitude}"
    elif ship:
        nav_url = f"https://maps.google.com/?q={ship.address_line_1},+{ship.city},+{ship.pincode}"

    return {
        "assignment_id": str(a.id),
        "order_id": str(o.id),
        "order_number": o.order_number,
        "assignment_status": a.status,
        "order_status": o.status.value,
        "payment_method": o.payment_method.value,
        "payment_status": o.payment_status.value,
        "cod_amount": float(o.total_amount) if o.payment_method == PaymentMethod.COD else 0.0,
        "total_amount": float(o.total_amount),
        "customer": {
            "name": ship.name if ship else (o.user.name if o.user else ""),
            "phone": ship.phone if ship else (o.user.phone if o.user else ""),
        },
        "shipping_address": (
            {
                "address_line_1": ship.address_line_1,
                "address_line_2": ship.address_line_2,
                "city": ship.city,
                "state": ship.state,
                "pincode": ship.pincode,
                "delivery_instructions": ship.delivery_instructions,
                "navigation_url": nav_url,
            }
            if ship
            else None
        ),
        "items": [
            {
                "product_name": i.product_name,
                "product_sku": i.product_sku,
                "quantity": i.quantity,
            }
            for i in o.items
        ],
        "assigned_at": a.assigned_at,
        "pickup_confirmed_at": a.pickup_confirmed_at,
        "out_for_delivery_at": a.out_for_delivery_at,
        "delivered_at": a.delivered_at,
    }


@router.get("/assigned-orders")
async def list_assigned_orders(
    request: Request,
    status: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_delivery),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(DeliveryAssignment)
        .options(
            selectinload(DeliveryAssignment.order).selectinload(Order.items),
            selectinload(DeliveryAssignment.order).selectinload(Order.addresses),
            selectinload(DeliveryAssignment.order).selectinload(Order.user),
        )
        .where(DeliveryAssignment.delivery_user_id == current_user.id)
    )
    if status:
        stmt = stmt.where(DeliveryAssignment.status == status)
    else:
        stmt = stmt.where(DeliveryAssignment.status.in_(["assigned", "picked_up", "out_for_delivery"]))

    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    res = await db.execute(
        stmt.order_by(DeliveryAssignment.assigned_at.desc())
        .offset((page - 1) * limit)
        .limit(limit)
    )
    return ok_response(
        data=[_serialize_assignment(a) for a in res.scalars().all()],
        message="Assigned orders retrieved",
        meta=build_pagination_meta(page, limit, total),
        request=request,
    )


@router.get("/orders/{order_id}")
async def get_delivery_order_detail(
    order_id: str,
    request: Request,
    current_user: User = Depends(require_delivery),
    db: AsyncSession = Depends(get_db),
):
    assignment, _ = await _get_owned_assignment(db, order_id, current_user)
    return ok_response(
        data=_serialize_assignment(assignment),
        message="Delivery order retrieved",
        request=request,
    )


@router.post("/orders/{order_id}/pickup")
async def confirm_pickup(
    order_id: str,
    payload: ConfirmPickupRequest,
    request: Request,
    current_user: User = Depends(require_delivery),
    db: AsyncSession = Depends(get_db),
):
    assignment, order = await _get_owned_assignment(db, order_id, current_user)
    assert_order_transition(order.status, OrderStatus.PICKED_UP)
    now = payload.picked_up_at or datetime.now(timezone.utc)

    assignment.status = "picked_up"
    assignment.pickup_confirmed_at = now
    if payload.warehouse_id:
        wh_uid = try_parse_uuid(payload.warehouse_id)
        if wh_uid:
            assignment.pickup_warehouse_id = wh_uid
    if payload.notes:
        assignment.notes = payload.notes
    assignment.version += 1

    order.status = OrderStatus.PICKED_UP
    db.add(
        OrderStatusHistory(
            order_id=order.id,
            status=OrderStatus.PICKED_UP,
            title="Picked Up",
            description=payload.notes or "Package picked up by delivery partner",
            performed_by=current_user.id,
        )
    )
    await db.flush()
    return ok_response(
        data=_serialize_assignment(assignment),
        message="Pickup confirmed",
        request=request,
    )


@router.post("/orders/{order_id}/out-for-delivery")
async def mark_out_for_delivery(
    order_id: str,
    request: Request,
    current_user: User = Depends(require_delivery),
    db: AsyncSession = Depends(get_db),
):
    assignment, order = await _get_owned_assignment(db, order_id, current_user)
    assert_order_transition(order.status, OrderStatus.OUT_FOR_DELIVERY)
    now = datetime.now(timezone.utc)

    assignment.status = "out_for_delivery"
    assignment.out_for_delivery_at = now
    assignment.version += 1
    order.status = OrderStatus.OUT_FOR_DELIVERY

    ship = next((addr for addr in order.addresses if addr.type == "shipping"), None)
    phone = ship.phone if ship else (order.user.phone or "+91 0000000000")

    otp_code = otp_manager.generate_otp()
    otp_hash = otp_manager.hash_otp(otp_code, str(assignment.id))
    db.add(
        DeliveryOTP(
            assignment_id=assignment.id,
            otp_hash=otp_hash,
            sent_to_phone=phone,
            expires_at=now + timedelta(minutes=10),
            max_attempts=3,
        )
    )

    db.add(
        OrderStatusHistory(
            order_id=order.id,
            status=OrderStatus.OUT_FOR_DELIVERY,
            title="Out for Delivery",
            description="Delivery partner is on the way. Share delivery OTP upon arrival.",
            performed_by=current_user.id,
        )
    )

    notif_msg = f"Your order {order.order_number} is out for delivery."
    if settings.is_development and settings.APP_DEBUG and not settings.SMTP_ENABLED:
        notif_msg = f"Your order {order.order_number} is out for delivery. Delivery OTP: {otp_code}"

    db.add(
        Notification(
            user_id=order.user_id,
            type=NotificationType.DELIVERY,
            title=f"Out for Delivery: {order.order_number}",
            message=notif_msg,
            link_url=f"/account/orders/{order.id}",
            metadata_json={"order_id": str(order.id)},
        )
    )

    if order.user:
        await send_email(
            db,
            to_email=order.user.email,
            to_name=order.user.name,
            subject=f"Out for Delivery: {order.order_number}",
            template_name="generic",
            variables={
                "heading": f"Order {order.order_number} is Out for Delivery!",
                "message": "Your MotoParts package is on the way. Please share the verification OTP below with your delivery partner upon receipt.",
                "extra_line": f"Delivery Verification OTP: {otp_code}",
                "otp": otp_code,
            },
        )

    await db.flush()
    # Delivery partner NEVER receives the OTP in this response
    return ok_response(
        data={
            "order_id": str(order.id),
            "order_number": order.order_number,
            "status": "out_for_delivery",
            "otp_dispatched": True,
        },
        message="Marked out for delivery and OTP sent to customer",
        request=request,
    )


@router.post("/orders/{order_id}/deliver")
async def complete_delivery(
    order_id: str,
    payload: CompleteDeliveryRequest,
    request: Request,
    current_user: User = Depends(require_delivery),
    db: AsyncSession = Depends(get_db),
):
    assignment, order = await _get_owned_assignment(db, order_id, current_user)
    assert_order_transition(order.status, OrderStatus.DELIVERED)
    now = payload.delivered_at or datetime.now(timezone.utc)

    otp_row = (
        await db.execute(
            select(DeliveryOTP)
            .where(
                DeliveryOTP.assignment_id == assignment.id,
                DeliveryOTP.verified_at.is_(None),
            )
            .order_by(DeliveryOTP.sent_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if otp_row is None:
        raise DeliveryOTPInvalidError(message="No active delivery OTP found")
    if otp_row.expires_at <= now:
        raise DeliveryOTPExpiredError()
    if otp_row.attempts >= otp_row.max_attempts:
        raise DeliveryOTPInvalidError(message="Maximum delivery OTP attempts exceeded")

    otp_row.attempts += 1
    if not otp_manager.verify_otp(payload.otp, str(assignment.id), otp_row.otp_hash):
        await db.flush()
        raise DeliveryOTPInvalidError()

    otp_row.verified_at = now

    if order.payment_method == PaymentMethod.COD:
        if order.payment_status != PaymentStatus.PAID:
            if not payload.cod_collected or payload.collected_amount is None:
                raise ValidationError(message="COD collection confirmation and amount required")
            collected = round_money(payload.collected_amount)
            if collected < Decimal(order.total_amount):
                raise ValidationError(message="Collected COD amount is less than order total")
            if order.payment:
                order.payment.status = PaymentStatus.PAID
                order.payment.collected_amount = collected
                order.payment.paid_at = now
                db.add(
                    PaymentTransaction(
                        payment_id=order.payment.id,
                        type="cod_collection",
                        amount=collected,
                        status="success",
                        notes=payload.notes or "Collected on delivery",
                        processed_by=current_user.id,
                    )
                )
            order.payment_status = PaymentStatus.PAID

    for img_url in payload.proof_images:
        db.add(
            DeliveryProof(
                assignment_id=assignment.id,
                proof_type="photo",
                file_url=img_url,
                uploaded_by=current_user.id,
            )
        )
    if payload.customer_signature:
        db.add(
            DeliveryProof(
                assignment_id=assignment.id,
                proof_type="signature",
                file_url=payload.customer_signature[:500],
                uploaded_by=current_user.id,
            )
        )
    db.add(
        DeliveryProof(
            assignment_id=assignment.id,
            proof_type="otp_verification",
            file_url="otp://verified",
            uploaded_by=current_user.id,
        )
    )

    assignment.status = "delivered"
    assignment.delivered_at = now
    assignment.version += 1

    order.status = OrderStatus.DELIVERED
    order.actual_delivery_date = now

    db.add(
        DeliveryAttempt(
            assignment_id=assignment.id,
            attempt_number=1,
            attempted_at=now,
            status="success",
            customer_contacted=True,
            contact_method="otp_verification",
            notes=payload.notes,
        )
    )
    db.add(
        OrderStatusHistory(
            order_id=order.id,
            status=OrderStatus.DELIVERED,
            title="Delivered",
            description="Order delivered and verified via customer OTP",
            performed_by=current_user.id,
        )
    )

    dp = (
        await db.execute(select(DeliveryProfile).where(DeliveryProfile.user_id == current_user.id))
    ).scalar_one_or_none()
    if dp is not None:
        dp.total_deliveries += 1
        dp.successful_deliveries += 1
        if not order.estimated_delivery_date or now.date() <= order.estimated_delivery_date:
            dp.on_time_deliveries += 1
        dp.is_available = True
        dp.current_order_id = None

    await db.flush()
    return ok_response(
        data=_serialize_assignment(assignment),
        message="Delivery completed successfully",
        request=request,
    )


@router.post("/orders/{order_id}/failed")
async def report_failed_delivery(
    order_id: str,
    payload: FailedDeliveryRequest,
    request: Request,
    current_user: User = Depends(require_delivery),
    db: AsyncSession = Depends(get_db),
):
    assignment, order = await _get_owned_assignment(db, order_id, current_user)
    assert_order_transition(order.status, OrderStatus.DELIVERY_FAILED)
    now = payload.attempted_at or datetime.now(timezone.utc)

    attempts_cnt = (
        await db.execute(
            select(func.count(DeliveryAttempt.id)).where(
                DeliveryAttempt.assignment_id == assignment.id
            )
        )
    ).scalar_one()

    db.add(
        DeliveryAttempt(
            assignment_id=assignment.id,
            attempt_number=attempts_cnt + 1,
            attempted_at=now,
            status="failed",
            failure_reason=payload.reason,
            failure_detail=payload.reason_detail,
            latitude=Decimal(str(payload.latitude)) if payload.latitude is not None else None,
            longitude=Decimal(str(payload.longitude)) if payload.longitude is not None else None,
        )
    )

    assignment.status = "failed"
    assignment.failed_at = now
    assignment.failure_reason = payload.reason
    assignment.failure_detail = payload.reason_detail
    assignment.version += 1

    order.status = OrderStatus.DELIVERY_FAILED
    db.add(
        OrderStatusHistory(
            order_id=order.id,
            status=OrderStatus.DELIVERY_FAILED,
            title="Delivery Failed",
            description=payload.reason_detail or payload.reason.value,
            performed_by=current_user.id,
        )
    )

    if payload.reschedule_requested:
        assert_order_transition(OrderStatus.DELIVERY_FAILED, OrderStatus.RESCHEDULED)
        order.status = OrderStatus.RESCHEDULED
        assignment.rescheduled_at = now
        assignment.rescheduled_date = payload.preferred_date
        db.add(
            OrderStatusHistory(
                order_id=order.id,
                status=OrderStatus.RESCHEDULED,
                title="Delivery Rescheduled",
                description=f"Rescheduled for {payload.preferred_date or 'next available slot'}",
                performed_by=current_user.id,
            )
        )

    dp = (
        await db.execute(select(DeliveryProfile).where(DeliveryProfile.user_id == current_user.id))
    ).scalar_one_or_none()
    if dp is not None:
        dp.total_deliveries += 1
        dp.failed_deliveries += 1

    await db.flush()
    return ok_response(
        data=_serialize_assignment(assignment),
        message="Delivery failure recorded",
        request=request,
    )


@router.post("/orders/{order_id}/proof")
async def upload_delivery_proof(
    order_id: str,
    request: Request,
    file: UploadFile = File(...),
    proof_type: str = Form(default="photo"),
    current_user: User = Depends(require_delivery),
    db: AsyncSession = Depends(get_db),
):
    assignment, _ = await _get_owned_assignment(db, order_id, current_user)
    saved = await storage_service.save_upload(
        file, folder="delivery_proofs", allowed_types=ALLOWED_IMAGE_TYPES, validate_image=True
    )
    proof = DeliveryProof(
        assignment_id=assignment.id,
        proof_type=proof_type,
        file_url=str(saved["url"]),
        file_type=str(saved["mime_type"]),
        file_size=int(saved["size"]),
        uploaded_by=current_user.id,
    )
    db.add(proof)
    await db.flush()
    return ok_response(
        data={"id": str(proof.id), "url": proof.file_url, "proof_type": proof.proof_type},
        message="Delivery proof uploaded",
        request=request,
    )


@router.get("/history")
async def delivery_history(
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_delivery),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(DeliveryAssignment)
        .options(
            selectinload(DeliveryAssignment.order).selectinload(Order.items),
            selectinload(DeliveryAssignment.order).selectinload(Order.addresses),
            selectinload(DeliveryAssignment.order).selectinload(Order.user),
        )
        .where(
            DeliveryAssignment.delivery_user_id == current_user.id,
            DeliveryAssignment.status.in_(["delivered", "failed", "returned"]),
        )
    )
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    res = await db.execute(
        stmt.order_by(DeliveryAssignment.updated_at.desc()).offset((page - 1) * limit).limit(limit)
    )
    return ok_response(
        data=[_serialize_assignment(a) for a in res.scalars().all()],
        message="Delivery history retrieved",
        meta=build_pagination_meta(page, limit, total),
        request=request,
    )


@router.get("/settlements")
async def list_cash_settlements(
    request: Request,
    current_user: User = Depends(require_delivery),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(CashSettlement)
        .where(CashSettlement.delivery_user_id == current_user.id)
        .order_by(CashSettlement.period_start.desc())
    )
    data = [
        {
            "id": str(s.id),
            "settlement_number": s.settlement_number,
            "period_start": s.period_start.isoformat(),
            "period_end": s.period_end.isoformat(),
            "total_collected": float(s.total_collected),
            "total_refunded": float(s.total_refunded),
            "net_amount": float(s.net_amount),
            "status": s.status,
            "paid_at": s.paid_at,
        }
        for s in res.scalars().all()
    ]
    return ok_response(data=data, message="Cash settlements retrieved", request=request)
