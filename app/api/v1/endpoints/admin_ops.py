"""
Admin operational endpoints: Dashboard, Orders, Customers, Delivery, Returns,
Coupons, Banners, Reviews, Shipping, Warehouses, Suppliers, CMS, Roles, Reports, Settings & Audit.
"""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.endpoints.reviews import recalculate_product_rating
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.permissions import ROLE_PERMISSIONS, Role, require_admin
from app.core.security import encrypt_pii, hash_password
from app.database.session import get_db
from app.models.cart import Coupon
from app.models.catalog import Product
from app.models.content_system import (
    AuditLog,
    Banner,
    CMSPage,
    ContactInquiry,
    Notification,
    ServiceablePostcode,
    ShippingZone,
    StoreSetting,
)
from app.models.delivery import CashSettlement, DeliveryAssignment
from app.models.enums import (
    NotificationType,
    OrderStatus,
    PaymentMethod,
    PaymentStatus,
    ReturnStatus,
    UserRole,
    UserStatus,
)
from app.models.inventory import Inventory, Supplier, Warehouse
from app.models.order import Order, OrderStatusHistory
from app.models.returns_reviews import Refund, ReturnRequest, Review
from app.models.user import Address, CustomerProfile, DeliveryProfile, User
from app.schemas.admin import (
    AdminBannerCreate,
    AdminBannerUpdate,
    AdminCMSPageCreate,
    AdminCouponCreate,
    AdminCouponUpdate,
    AdminCustomerStatusUpdate,
    AdminDeliveryPersonCreate,
    AdminDeliveryPersonUpdate,
    AdminOrderStatusUpdate,
    AdminPostcodeCreate,
    AdminSettingsUpdate,
    AdminShippingZoneCreate,
    AdminSupplierCreate,
    AdminWarehouseCreate,
    AssignDeliveryRequest,
)
from app.schemas.common import build_pagination_meta, ok_response
from app.services.audit_service import record_audit_log
from app.services.auth_service import validate_password_strength
from app.services.order_service import (
    assert_order_transition,
    serialize_order_detail,
    serialize_order_summary,
)
from app.utils.helpers import normalize_email, normalize_indian_phone, try_parse_uuid

router = APIRouter(prefix="/admin", tags=["Admin - Operations & Analytics"])


# -----------------------------------------------------------------------------
# Dashboard & Analytics
# -----------------------------------------------------------------------------
@router.get("/dashboard")
async def admin_dashboard(
    request: Request,
    period: str = Query(default="month"),
    date_from: Optional[datetime] = Query(default=None),
    date_to: Optional[datetime] = Query(default=None),
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    total_rev = (
        await db.execute(
            select(func.coalesce(func.sum(Order.total_amount), 0)).where(
                Order.deleted_at.is_(None),
                Order.status.notin_([OrderStatus.CANCELLED, OrderStatus.RETURNED]),
            )
        )
    ).scalar_one()

    today_rev = (
        await db.execute(
            select(func.coalesce(func.sum(Order.total_amount), 0)).where(
                Order.deleted_at.is_(None),
                Order.created_at >= today_start,
                Order.status.notin_([OrderStatus.CANCELLED, OrderStatus.RETURNED]),
            )
        )
    ).scalar_one()

    total_orders = (
        await db.execute(select(func.count(Order.id)).where(Order.deleted_at.is_(None)))
    ).scalar_one()
    pending_orders = (
        await db.execute(
            select(func.count(Order.id)).where(
                Order.deleted_at.is_(None),
                Order.status.in_([
                    OrderStatus.PENDING,
                    OrderStatus.CONFIRMED,
                    OrderStatus.PROCESSING,
                    OrderStatus.PACKED,
                ]),
            )
        )
    ).scalar_one()
    delivered_orders = (
        await db.execute(
            select(func.count(Order.id)).where(
                Order.deleted_at.is_(None), Order.status == OrderStatus.DELIVERED
            )
        )
    ).scalar_one()
    total_customers = (
        await db.execute(
            select(func.count(User.id)).where(
                User.role == UserRole.CUSTOMER,
                User.status == UserStatus.ACTIVE,
                User.deleted_at.is_(None),
            )
        )
    ).scalar_one()
    low_stock_cnt = (
        await db.execute(
            select(func.count(Inventory.id)).where(
                Inventory.available_quantity <= Inventory.reorder_point
            )
        )
    ).scalar_one()
    pending_returns = (
        await db.execute(
            select(func.count(ReturnRequest.id)).where(
                ReturnRequest.status == ReturnStatus.REQUESTED
            )
        )
    ).scalar_one()

    recent_orders_res = await db.execute(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.addresses), selectinload(Order.timeline))
        .where(Order.deleted_at.is_(None))
        .order_by(Order.created_at.desc())
        .limit(10)
    )
    recent_orders = [serialize_order_summary(o) for o in recent_orders_res.scalars().all()]

    low_stock_res = await db.execute(
        select(Inventory, Product)
        .join(Product, Inventory.product_id == Product.id)
        .where(Product.deleted_at.is_(None), Inventory.available_quantity <= Inventory.reorder_point)
        .order_by(Inventory.available_quantity.asc())
        .limit(10)
    )
    low_stock_alerts = [
        {"product_id": str(p.id), "sku": p.sku, "name": p.name, "stock": inv.available_quantity}
        for inv, p in low_stock_res.all()
    ]

    return ok_response(
        data={
            "kpis": {
                "total_revenue": float(total_rev),
                "today_revenue": float(today_rev),
                "total_orders": total_orders,
                "pending_orders": pending_orders,
                "delivered_orders": delivered_orders,
                "total_customers": total_customers,
                "low_stock_products": low_stock_cnt,
                "pending_returns": pending_returns,
            },
            "recent_orders": recent_orders,
            "low_stock_alerts": low_stock_alerts,
            "period": period,
        },
        message="Dashboard retrieved",
        request=request,
    )


# -----------------------------------------------------------------------------
# Admin Orders Management
# -----------------------------------------------------------------------------
@router.get("/orders")
async def admin_list_orders(
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    status: Optional[OrderStatus] = Query(default=None),
    search: Optional[str] = Query(default=None),
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.addresses), selectinload(Order.timeline))
        .where(Order.deleted_at.is_(None))
    )
    if status:
        stmt = stmt.where(Order.status == status)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(Order.order_number.ilike(term))
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    res = await db.execute(
        stmt.order_by(Order.created_at.desc()).offset((page - 1) * limit).limit(limit)
    )
    return ok_response(
        data=[serialize_order_summary(o) for o in res.scalars().all()],
        message="Orders retrieved",
        meta=build_pagination_meta(page, limit, total),
        request=request,
    )


@router.get("/orders/{order_id}")
async def admin_get_order(
    order_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(order_id)
    stmt = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.addresses), selectinload(Order.timeline))
        .where(Order.deleted_at.is_(None))
    )
    stmt = stmt.where(Order.id == uid if uid else Order.order_number == order_id)
    order = (await db.execute(stmt)).scalar_one_or_none()
    if order is None:
        raise NotFoundError(message="Order not found", resource_type="order")
    return ok_response(data=serialize_order_detail(order), message="Order retrieved", request=request)


@router.patch("/orders/{order_id}/status")
async def admin_update_order_status(
    order_id: str,
    payload: AdminOrderStatusUpdate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(order_id)
    order = (
        await db.execute(
            select(Order)
            .options(selectinload(Order.items), selectinload(Order.addresses), selectinload(Order.timeline))
            .where(Order.id == uid, Order.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if order is None:
        raise NotFoundError(message="Order not found", resource_type="order")

    assert_order_transition(order.status, payload.status)
    order.status = payload.status
    if payload.tracking_number:
        order.tracking_number = payload.tracking_number
    if payload.courier_name:
        order.courier_name = payload.courier_name
    if payload.status == OrderStatus.CANCELLED:
        order.cancellation_reason = payload.cancellation_reason or "Cancelled by admin"
        order.cancelled_at = datetime.now(timezone.utc)
        order.cancelled_by = current_user.id

    db.add(
        OrderStatusHistory(
            order_id=order.id,
            status=payload.status,
            title=payload.status.value.replace("_", " ").title(),
            description=payload.notes or f"Order moved to {payload.status.value}",
            performed_by=current_user.id,
        )
    )
    db.add(
        Notification(
            user_id=order.user_id,
            type=NotificationType.ORDER,
            title=f"Order {order.order_number} Updated",
            message=f"Your order status is now: {payload.status.value.replace('_', ' ').title()}",
            link_url=f"/account/orders/{order.id}",
        )
    )
    await db.flush()
    await record_audit_log(
        db,
        action="update_order_status",
        resource_type="order",
        user_id=current_user.id,
        resource_id=order.id,
        new_values={"status": payload.status.value},
        request=request,
    )
    await db.flush()
    refreshed = (
        await db.execute(
            select(Order)
            .options(selectinload(Order.items), selectinload(Order.addresses), selectinload(Order.timeline))
            .where(Order.id == order.id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    return ok_response(data=serialize_order_detail(refreshed), message="Order status updated", request=request)


@router.post("/orders/{order_id}/assign-delivery")
async def admin_assign_delivery(
    order_id: str,
    payload: AssignDeliveryRequest,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    oid = try_parse_uuid(order_id)
    duid = try_parse_uuid(payload.delivery_user_id)
    if not oid or not duid:
        raise ValidationError(message="Valid order_id and delivery_user_id UUIDs required")

    order = (
        await db.execute(
            select(Order)
            .options(selectinload(Order.items), selectinload(Order.addresses), selectinload(Order.timeline))
            .where(Order.id == oid, Order.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if order is None:
        raise NotFoundError(message="Order not found")

    del_user = (
        await db.execute(
            select(User).where(User.id == duid, User.role == UserRole.DELIVERY, User.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if del_user is None:
        raise NotFoundError(message="Delivery partner not found")

    assert_order_transition(order.status, OrderStatus.ASSIGNED)
    assignment = DeliveryAssignment(
        order_id=order.id,
        delivery_user_id=del_user.id,
        assigned_by=current_user.id,
        pickup_warehouse_id=try_parse_uuid(payload.pickup_warehouse_id) if payload.pickup_warehouse_id else None,
        status="assigned",
        notes=payload.notes,
    )
    db.add(assignment)
    order.status = OrderStatus.ASSIGNED
    db.add(
        OrderStatusHistory(
            order_id=order.id,
            status=OrderStatus.ASSIGNED,
            title="Delivery Partner Assigned",
            description=f"Assigned to {del_user.name or del_user.email}",
            performed_by=current_user.id,
        )
    )
    db.add(
        Notification(
            user_id=del_user.id,
            type=NotificationType.DELIVERY,
            title=f"New Assignment: {order.order_number}",
            message=f"Order {order.order_number} has been assigned to you for pickup.",
        )
    )
    await db.flush()
    return ok_response(
        data={"assignment_id": str(assignment.id), "order_id": str(order.id), "status": order.status.value},
        message="Delivery partner assigned",
        request=request,
    )


@router.get("/orders/{order_id}/timeline")
async def admin_order_timeline(
    order_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(order_id)
    res = await db.execute(
        select(OrderStatusHistory)
        .where(OrderStatusHistory.order_id == uid)
        .order_by(OrderStatusHistory.created_at)
    )
    return ok_response(
        data=[
            {"id": str(t.id), "status": t.status.value, "title": t.title, "description": t.description, "timestamp": t.created_at}
            for t in res.scalars().all()
        ],
        message="Order timeline retrieved",
        request=request,
    )


# -----------------------------------------------------------------------------
# Admin Customers
# -----------------------------------------------------------------------------
@router.get("/customers")
async def admin_list_customers(
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    search: Optional[str] = Query(default=None),
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(User, CustomerProfile)
        .outerjoin(CustomerProfile, User.id == CustomerProfile.user_id)
        .where(User.role == UserRole.CUSTOMER, User.deleted_at.is_(None))
    )
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(or_(User.name.ilike(term), User.email.ilike(term)))
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    res = await db.execute(stmt.order_by(User.created_at.desc()).offset((page - 1) * limit).limit(limit))
    data = [
        {
            "id": str(u.id),
            "name": u.name,
            "email": u.email,
            "phone": u.phone,
            "status": u.status.value,
            "orders_count": cp.total_orders if cp else 0,
            "total_spent": float(cp.total_spent) if cp else 0.0,
            "joined_at": u.created_at,
        }
        for u, cp in res.all()
    ]
    return ok_response(
        data=data,
        message="Customers retrieved",
        meta=build_pagination_meta(page, limit, total),
        request=request,
    )


@router.get("/customers/{customer_id}")
async def admin_get_customer(
    customer_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(customer_id)
    row = (
        await db.execute(
            select(User, CustomerProfile)
            .outerjoin(CustomerProfile, User.id == CustomerProfile.user_id)
            .where(User.id == uid, User.role == UserRole.CUSTOMER, User.deleted_at.is_(None))
        )
    ).one_or_none()
    if row is None:
        raise NotFoundError(message="Customer not found")
    u, cp = row
    return ok_response(
        data={
            "id": str(u.id),
            "name": u.name,
            "email": u.email,
            "phone": u.phone,
            "status": u.status.value,
            "orders_count": cp.total_orders if cp else 0,
            "total_spent": float(cp.total_spent) if cp else 0.0,
            "created_at": u.created_at,
        },
        message="Customer retrieved",
        request=request,
    )


@router.patch("/customers/{customer_id}/status")
async def admin_update_customer_status(
    customer_id: str,
    payload: AdminCustomerStatusUpdate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(customer_id)
    u = (
        await db.execute(select(User).where(User.id == uid, User.role == UserRole.CUSTOMER, User.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if u is None:
        raise NotFoundError(message="Customer not found")
    u.status = payload.status
    await db.flush()
    return ok_response(data={"id": str(u.id), "status": u.status.value}, message="Customer status updated", request=request)


@router.get("/customers/{customer_id}/orders")
async def admin_customer_orders(
    customer_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(customer_id)
    res = await db.execute(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.addresses), selectinload(Order.timeline))
        .where(Order.user_id == uid, Order.deleted_at.is_(None))
        .order_by(Order.created_at.desc())
    )
    return ok_response(
        data=[serialize_order_summary(o) for o in res.scalars().all()],
        message="Customer orders retrieved",
        request=request,
    )


@router.get("/customers/{customer_id}/addresses")
async def admin_customer_addresses(
    customer_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(customer_id)
    res = await db.execute(
        select(Address).where(Address.user_id == uid, Address.deleted_at.is_(None))
    )
    return ok_response(
        data=[
            {
                "id": str(a.id),
                "type": a.type.value,
                "name": a.name,
                "phone": a.phone,
                "address_line_1": a.address_line_1,
                "city": a.city,
                "state": a.state,
                "pincode": a.pincode,
                "is_default": a.is_default,
            }
            for a in res.scalars().all()
        ],
        message="Customer addresses retrieved",
        request=request,
    )


# -----------------------------------------------------------------------------
# Admin Delivery Personnel
# -----------------------------------------------------------------------------
@router.get("/delivery-personnel")
async def admin_list_delivery_personnel(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(User, DeliveryProfile)
        .join(DeliveryProfile, User.id == DeliveryProfile.user_id)
        .where(User.role == UserRole.DELIVERY, User.deleted_at.is_(None))
        .order_by(User.created_at.desc())
    )
    data = [
        {
            "id": str(u.id),
            "email": u.email,
            "name": u.name,
            "status": u.status.value,
            "employee_id": dp.employee_id,
            "phone": dp.phone,
            "vehicle_type": dp.vehicle_type,
            "vehicle_number": dp.vehicle_number,
            "is_available": dp.is_available,
            "rating": float(dp.rating),
            "total_deliveries": dp.total_deliveries,
            "successful_deliveries": dp.successful_deliveries,
        }
        for u, dp in res.all()
    ]
    return ok_response(data=data, message="Delivery personnel retrieved", request=request)


@router.post("/delivery-personnel", status_code=201)
async def admin_create_delivery_person(
    payload: AdminDeliveryPersonCreate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    email_norm = normalize_email(payload.email)
    dup = (
        await db.execute(select(User).where(User.email_normalized == email_norm, User.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if dup is not None:
        raise ConflictError(message="Account with this email already exists")

    validate_password_strength(payload.password)
    u = User(
        email=email_norm,
        password_hash=hash_password(payload.password),
        role=UserRole.DELIVERY,
        status=UserStatus.ACTIVE,
        email_verified=True,
        phone=normalize_indian_phone(payload.phone),
        name=payload.name.strip(),
    )
    db.add(u)
    await db.flush()

    dp = DeliveryProfile(
        user_id=u.id,
        employee_id=payload.employee_id.strip(),
        phone=normalize_indian_phone(payload.phone),
        vehicle_type=payload.vehicle_type,
        vehicle_number=payload.vehicle_number,
        license_number=payload.license_number,
        aadhaar_encrypted=encrypt_pii(payload.aadhaar_number),
        pan_encrypted=encrypt_pii(payload.pan_number),
        bank_account_encrypted=encrypt_pii(payload.bank_account_number),
        bank_ifsc=payload.bank_ifsc,
        bank_account_holder=payload.bank_account_holder,
    )
    db.add(dp)
    await db.flush()
    return ok_response(
        data={"id": str(u.id), "email": u.email, "name": u.name, "employee_id": dp.employee_id},
        message="Delivery partner created",
        request=request,
    )


@router.get("/delivery-personnel/{person_id}")
async def admin_get_delivery_person(
    person_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(person_id)
    row = (
        await db.execute(
            select(User, DeliveryProfile)
            .join(DeliveryProfile, User.id == DeliveryProfile.user_id)
            .where(User.id == uid, User.role == UserRole.DELIVERY, User.deleted_at.is_(None))
        )
    ).one_or_none()
    if row is None:
        raise NotFoundError(message="Delivery partner not found")
    u, dp = row
    return ok_response(
        data={
            "id": str(u.id),
            "email": u.email,
            "name": u.name,
            "status": u.status.value,
            "employee_id": dp.employee_id,
            "phone": dp.phone,
            "vehicle_type": dp.vehicle_type,
            "vehicle_number": dp.vehicle_number,
            "is_available": dp.is_available,
            "total_deliveries": dp.total_deliveries,
            "successful_deliveries": dp.successful_deliveries,
            "failed_deliveries": dp.failed_deliveries,
        },
        message="Delivery partner retrieved",
        request=request,
    )


@router.patch("/delivery-personnel/{person_id}")
async def admin_update_delivery_person(
    person_id: str,
    payload: AdminDeliveryPersonUpdate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(person_id)
    row = (
        await db.execute(
            select(User, DeliveryProfile)
            .join(DeliveryProfile, User.id == DeliveryProfile.user_id)
            .where(User.id == uid, User.role == UserRole.DELIVERY, User.deleted_at.is_(None))
        )
    ).one_or_none()
    if row is None:
        raise NotFoundError(message="Delivery partner not found")
    u, dp = row
    if payload.name is not None:
        u.name = payload.name.strip()
    if payload.phone is not None:
        u.phone = normalize_indian_phone(payload.phone)
        dp.phone = u.phone
    if payload.vehicle_type is not None:
        dp.vehicle_type = payload.vehicle_type
    if payload.vehicle_number is not None:
        dp.vehicle_number = payload.vehicle_number
    if payload.is_available is not None:
        dp.is_available = payload.is_available
    await db.flush()
    return ok_response(data={"id": str(u.id), "name": u.name, "is_available": dp.is_available}, message="Delivery partner updated", request=request)


@router.patch("/delivery-personnel/{person_id}/status")
async def admin_update_delivery_status(
    person_id: str,
    payload: AdminCustomerStatusUpdate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(person_id)
    u = (await db.execute(select(User).where(User.id == uid, User.role == UserRole.DELIVERY))).scalar_one_or_none()
    if u is None:
        raise NotFoundError(message="Delivery partner not found")
    u.status = payload.status
    await db.flush()
    return ok_response(data={"id": str(u.id), "status": u.status.value}, message="Delivery partner status updated", request=request)


@router.get("/delivery-personnel/{person_id}/performance")
async def admin_delivery_performance(
    person_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(person_id)
    dp = (await db.execute(select(DeliveryProfile).where(DeliveryProfile.user_id == uid))).scalar_one_or_none()
    if dp is None:
        raise NotFoundError(message="Delivery partner not found")
    on_time_rate = (
        round((dp.on_time_deliveries / dp.successful_deliveries) * 100, 2)
        if dp.successful_deliveries > 0
        else 100.0
    )
    return ok_response(
        data={
            "delivery_user_id": str(dp.user_id),
            "employee_id": dp.employee_id,
            "total_deliveries": dp.total_deliveries,
            "successful_deliveries": dp.successful_deliveries,
            "failed_deliveries": dp.failed_deliveries,
            "on_time_deliveries": dp.on_time_deliveries,
            "on_time_rate_percent": on_time_rate,
            "rating": float(dp.rating),
        },
        message="Delivery performance retrieved",
        request=request,
    )


@router.get("/delivery-personnel/{person_id}/settlements")
async def admin_delivery_settlements(
    person_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(person_id)
    res = await db.execute(
        select(CashSettlement).where(CashSettlement.delivery_user_id == uid).order_by(CashSettlement.period_start.desc())
    )
    data = [
        {
            "id": str(s.id),
            "settlement_number": s.settlement_number,
            "total_collected": float(s.total_collected),
            "net_amount": float(s.net_amount),
            "status": s.status,
        }
        for s in res.scalars().all()
    ]
    return ok_response(data=data, message="Settlements retrieved", request=request)


# -----------------------------------------------------------------------------
# Admin Returns listing
# -----------------------------------------------------------------------------
@router.get("/returns")
async def admin_list_returns(
    request: Request,
    status: Optional[ReturnStatus] = Query(default=None),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    from app.api.v1.endpoints.returns import _serialize_return

    stmt = select(ReturnRequest).options(selectinload(ReturnRequest.items), selectinload(ReturnRequest.refund))
    if status:
        stmt = stmt.where(ReturnRequest.status == status)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    res = await db.execute(stmt.order_by(ReturnRequest.created_at.desc()).offset((page - 1) * limit).limit(limit))
    return ok_response(
        data=[_serialize_return(r) for r in res.scalars().all()],
        message="Returns retrieved",
        meta=build_pagination_meta(page, limit, total),
        request=request,
    )


@router.get("/returns/{return_id}")
async def admin_get_return(
    return_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    from app.api.v1.endpoints.returns import _serialize_return

    uid = try_parse_uuid(return_id)
    ret = (
        await db.execute(
            select(ReturnRequest)
            .options(selectinload(ReturnRequest.items), selectinload(ReturnRequest.refund))
            .where(ReturnRequest.id == uid)
        )
    ).scalar_one_or_none()
    if ret is None:
        raise NotFoundError(message="Return request not found")
    return ok_response(data=_serialize_return(ret), message="Return retrieved", request=request)


# -----------------------------------------------------------------------------
# Coupons, Banners, Reviews Moderation
# -----------------------------------------------------------------------------
@router.get("/coupons")
async def admin_list_coupons(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Coupon).where(Coupon.deleted_at.is_(None)).order_by(Coupon.created_at.desc()))
    data = [
        {
            "id": str(c.id),
            "code": c.code,
            "description": c.description,
            "type": c.type.value,
            "value": float(c.value),
            "min_order_amount": float(c.min_order_amount),
            "max_discount_amount": float(c.max_discount_amount) if c.max_discount_amount else None,
            "usage_limit": c.usage_limit,
            "used_count": c.used_count,
            "valid_from": c.valid_from,
            "valid_until": c.valid_until,
            "is_active": c.is_active,
        }
        for c in res.scalars().all()
    ]
    return ok_response(data=data, message="Coupons retrieved", request=request)


@router.post("/coupons", status_code=201)
async def admin_create_coupon(
    payload: AdminCouponCreate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    c = Coupon(
        code=payload.code.strip().upper(),
        description=payload.description,
        type=payload.type,
        value=payload.value,
        min_order_amount=payload.min_order_amount,
        max_discount_amount=payload.max_discount_amount,
        valid_from=payload.valid_from,
        valid_until=payload.valid_until,
        usage_limit=payload.usage_limit,
        per_user_limit=payload.per_user_limit,
        is_active=payload.is_active,
        new_users_only=payload.new_users_only,
    )
    db.add(c)
    await db.flush()
    return ok_response(data={"id": str(c.id), "code": c.code}, message="Coupon created", request=request)


@router.get("/coupons/{coupon_id}")
@router.patch("/coupons/{coupon_id}")
@router.delete("/coupons/{coupon_id}")
async def admin_coupon_ops(
    coupon_id: str,
    request: Request,
    payload: Optional[AdminCouponUpdate] = None,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(coupon_id)
    c = (await db.execute(select(Coupon).where(Coupon.id == uid, Coupon.deleted_at.is_(None)))).scalar_one_or_none()
    if c is None:
        raise NotFoundError(message="Coupon not found")
    if request.method == "DELETE":
        c.is_active = False
        c.deleted_at = datetime.now(timezone.utc)
        await db.flush()
        return ok_response(message="Coupon deactivated", request=request)
    if request.method == "PATCH" and payload is not None:
        for k, v in payload.model_dump(exclude_unset=True).items():
            setattr(c, k, v)
        await db.flush()
    return ok_response(data={"id": str(c.id), "code": c.code, "is_active": c.is_active}, message="Coupon", request=request)


@router.get("/banners")
async def admin_list_banners(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Banner).where(Banner.deleted_at.is_(None)).order_by(Banner.display_order))
    return ok_response(
        data=[
            {
                "id": str(b.id),
                "title": b.title,
                "subtitle": b.subtitle,
                "image_url": b.image_url,
                "link_url": b.link_url,
                "position": b.position.value,
                "is_active": b.is_active,
            }
            for b in res.scalars().all()
        ],
        message="Banners retrieved",
        request=request,
    )


@router.post("/banners", status_code=201)
async def admin_create_banner(
    payload: AdminBannerCreate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    b = Banner(**payload.model_dump())
    db.add(b)
    await db.flush()
    return ok_response(data={"id": str(b.id), "title": b.title}, message="Banner created", request=request)


@router.get("/banners/{banner_id}")
@router.patch("/banners/{banner_id}")
@router.delete("/banners/{banner_id}")
async def admin_banner_ops(
    banner_id: str,
    request: Request,
    payload: Optional[AdminBannerUpdate] = None,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(banner_id)
    b = (await db.execute(select(Banner).where(Banner.id == uid, Banner.deleted_at.is_(None)))).scalar_one_or_none()
    if b is None:
        raise NotFoundError(message="Banner not found")
    if request.method == "DELETE":
        b.is_active = False
        b.deleted_at = datetime.now(timezone.utc)
        await db.flush()
        return ok_response(message="Banner deleted", request=request)
    if request.method == "PATCH" and payload is not None:
        for k, v in payload.model_dump(exclude_unset=True).items():
            setattr(b, k, v)
        await db.flush()
    return ok_response(data={"id": str(b.id), "title": b.title, "is_active": b.is_active}, message="Banner", request=request)


@router.get("/reviews")
async def admin_list_reviews(
    request: Request,
    is_approved: Optional[bool] = Query(default=None),
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Review).options(selectinload(Review.user), selectinload(Review.product)).where(Review.deleted_at.is_(None))
    if is_approved is not None:
        stmt = stmt.where(Review.is_approved == is_approved)
    res = await db.execute(stmt.order_by(Review.created_at.desc()).limit(100))
    return ok_response(
        data=[
            {
                "id": str(r.id),
                "product_id": str(r.product_id),
                "product_name": r.product.name if r.product else "",
                "user_name": r.user.name if r.user else "",
                "rating": r.rating,
                "title": r.title,
                "comment": r.comment,
                "is_approved": r.is_approved,
                "created_at": r.created_at,
            }
            for r in res.scalars().all()
        ],
        message="Reviews retrieved",
        request=request,
    )


@router.patch("/reviews/{review_id}/approve")
async def admin_approve_review(
    review_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(review_id)
    rev = (await db.execute(select(Review).where(Review.id == uid, Review.deleted_at.is_(None)))).scalar_one_or_none()
    if rev is None:
        raise NotFoundError(message="Review not found")
    rev.is_approved = True
    rev.approved_by = current_user.id
    rev.approved_at = datetime.now(timezone.utc)
    await db.flush()
    await recalculate_product_rating(db, rev.product_id)
    return ok_response(data={"id": str(rev.id), "is_approved": True}, message="Review approved", request=request)


@router.patch("/reviews/{review_id}/reject")
async def admin_reject_review(
    review_id: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(review_id)
    rev = (await db.execute(select(Review).where(Review.id == uid, Review.deleted_at.is_(None)))).scalar_one_or_none()
    if rev is None:
        raise NotFoundError(message="Review not found")
    rev.is_approved = False
    rev.deleted_at = datetime.now(timezone.utc)
    await db.flush()
    await recalculate_product_rating(db, rev.product_id)
    return ok_response(message="Review rejected", request=request)


# -----------------------------------------------------------------------------
# Shipping Zones, Serviceable Postcodes, Warehouses, Suppliers, CMS, Inquiries, Roles
# -----------------------------------------------------------------------------
@router.get("/shipping-zones")
async def admin_list_shipping_zones(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(ShippingZone).order_by(ShippingZone.priority.desc()))
    return ok_response(
        data=[
            {
                "id": str(z.id),
                "name": z.name,
                "base_shipping_cost": float(z.base_shipping_cost),
                "free_shipping_threshold": float(z.free_shipping_threshold),
                "express_shipping_cost": float(z.express_shipping_cost),
                "cod_available": z.cod_available,
                "is_active": z.is_active,
            }
            for z in res.scalars().all()
        ],
        message="Shipping zones retrieved",
        request=request,
    )


@router.post("/shipping-zones", status_code=201)
async def admin_create_shipping_zone(
    payload: AdminShippingZoneCreate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    z = ShippingZone(**payload.model_dump())
    db.add(z)
    await db.flush()
    return ok_response(data={"id": str(z.id), "name": z.name}, message="Shipping zone created", request=request)


@router.get("/shipping-zones/{zone_id}")
@router.patch("/shipping-zones/{zone_id}")
@router.delete("/shipping-zones/{zone_id}")
async def admin_shipping_zone_ops(
    zone_id: str,
    request: Request,
    payload: Optional[AdminShippingZoneCreate] = None,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    uid = try_parse_uuid(zone_id)
    z = (await db.execute(select(ShippingZone).where(ShippingZone.id == uid))).scalar_one_or_none()
    if z is None:
        raise NotFoundError(message="Shipping zone not found")
    if request.method == "DELETE":
        await db.delete(z)
        await db.flush()
        return ok_response(message="Shipping zone deleted", request=request)
    if request.method == "PATCH" and payload is not None:
        for k, v in payload.model_dump().items():
            setattr(z, k, v)
        await db.flush()
    return ok_response(data={"id": str(z.id), "name": z.name}, message="Shipping zone", request=request)


@router.get("/serviceable-postcodes")
async def admin_list_postcodes(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(ServiceablePostcode).order_by(ServiceablePostcode.pincode))
    return ok_response(
        data=[
            {
                "id": str(p.id),
                "pincode": p.pincode,
                "city": p.city,
                "state": p.state,
                "is_serviceable": p.is_serviceable,
                "cod_available": p.cod_available,
            }
            for p in res.scalars().all()
        ],
        message="Serviceable postcodes retrieved",
        request=request,
    )


@router.post("/serviceable-postcodes", status_code=201)
async def admin_create_postcode(
    payload: AdminPostcodeCreate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    pc = ServiceablePostcode(
        pincode=payload.pincode,
        city=payload.city,
        state=payload.state,
        shipping_zone_id=try_parse_uuid(payload.shipping_zone_id) if payload.shipping_zone_id else None,
        is_serviceable=payload.is_serviceable,
        delivery_days_min=payload.delivery_days_min,
        delivery_days_max=payload.delivery_days_max,
        cod_available=payload.cod_available,
    )
    db.add(pc)
    await db.flush()
    return ok_response(data={"id": str(pc.id), "pincode": pc.pincode}, message="Postcode added", request=request)


@router.delete("/serviceable-postcodes/{pincode}")
async def admin_delete_postcode(
    pincode: str,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    pc = (await db.execute(select(ServiceablePostcode).where(ServiceablePostcode.pincode == pincode))).scalar_one_or_none()
    if pc is None:
        raise NotFoundError(message="Postcode not found")
    await db.delete(pc)
    await db.flush()
    return ok_response(message="Postcode deleted", request=request)


@router.get("/warehouses")
async def admin_list_warehouses(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Warehouse).where(Warehouse.deleted_at.is_(None)).order_by(Warehouse.code))
    return ok_response(
        data=[
            {
                "id": str(w.id),
                "code": w.code,
                "name": w.name,
                "city": w.city,
                "state": w.state,
                "capacity_percent": w.capacity_percent,
                "total_skus": w.total_skus,
                "manager_name": w.manager_name,
                "is_active": w.is_active,
            }
            for w in res.scalars().all()
        ],
        message="Warehouses retrieved",
        request=request,
    )


@router.post("/warehouses", status_code=201)
async def admin_create_warehouse(
    payload: AdminWarehouseCreate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    w = Warehouse(**payload.model_dump())
    db.add(w)
    await db.flush()
    return ok_response(data={"id": str(w.id), "code": w.code, "name": w.name}, message="Warehouse created", request=request)


@router.get("/suppliers")
async def admin_list_suppliers(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Supplier).where(Supplier.deleted_at.is_(None)).order_by(Supplier.name))
    return ok_response(
        data=[
            {
                "id": str(s.id),
                "name": s.name,
                "contact_person": s.contact_person,
                "email": s.email,
                "phone": s.phone,
                "city": s.city,
                "categories": s.categories or [],
                "lead_time_days": s.lead_time_days,
                "rating": float(s.rating),
                "status": "active" if s.is_active else "inactive",
            }
            for s in res.scalars().all()
        ],
        message="Suppliers retrieved",
        request=request,
    )


@router.post("/suppliers", status_code=201)
async def admin_create_supplier(
    payload: AdminSupplierCreate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    s = Supplier(**payload.model_dump())
    db.add(s)
    await db.flush()
    return ok_response(data={"id": str(s.id), "name": s.name}, message="Supplier created", request=request)


@router.get("/content")
async def admin_list_cms_pages(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(CMSPage).where(CMSPage.deleted_at.is_(None)).order_by(CMSPage.title))
    return ok_response(
        data=[
            {
                "id": str(p.id),
                "title": p.title,
                "slug": p.slug,
                "is_published": p.is_published,
                "updated_at": p.updated_at,
            }
            for p in res.scalars().all()
        ],
        message="CMS pages retrieved",
        request=request,
    )


@router.post("/content", status_code=201)
async def admin_upsert_cms_page(
    payload: AdminCMSPageCreate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    p = CMSPage(
        title=payload.title,
        slug=payload.slug.lstrip("/"),
        content=payload.content,
        excerpt=payload.excerpt,
        meta_title=payload.meta_title,
        meta_description=payload.meta_description,
        is_published=payload.is_published,
        updated_by=current_user.id,
    )
    db.add(p)
    await db.flush()
    return ok_response(data={"id": str(p.id), "slug": p.slug}, message="CMS page created", request=request)


@router.get("/inquiries")
async def admin_list_contact_inquiries(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(ContactInquiry).order_by(ContactInquiry.created_at.desc()).limit(100))
    return ok_response(
        data=[
            {
                "id": str(i.id),
                "name": i.name,
                "email": i.email,
                "subject": i.subject,
                "message": i.message,
                "status": i.status,
                "created_at": i.created_at,
            }
            for i in res.scalars().all()
        ],
        message="Inquiries retrieved",
        request=request,
    )


@router.get("/roles")
async def admin_list_roles(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    counts_res = await db.execute(
        select(User.role, func.count(User.id))
        .where(User.deleted_at.is_(None))
        .group_by(User.role)
    )
    counts = {r.value: cnt for r, cnt in counts_res.all()}
    data = [
        {
            "role": role.value,
            "users": counts.get(role.value, 0),
            "permissions": sorted(p.value for p in ROLE_PERMISSIONS[role]),
        }
        for role in (Role.CUSTOMER, Role.ADMIN, Role.DELIVERY)
    ]
    return ok_response(data=data, message="Roles retrieved", request=request)


# -----------------------------------------------------------------------------
# Settings, Reports & Audit Logs
# -----------------------------------------------------------------------------
@router.get("/settings")
async def admin_get_settings(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(StoreSetting))
    return ok_response(
        data={s.key: s.value for s in res.scalars().all()},
        message="Settings retrieved",
        request=request,
    )


@router.patch("/settings")
async def admin_update_settings(
    payload: AdminSettingsUpdate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    for key, val in payload.settings.items():
        existing = (await db.execute(select(StoreSetting).where(StoreSetting.key == key))).scalar_one_or_none()
        if existing is None:
            db.add(StoreSetting(key=key, value=val if isinstance(val, dict) else {"value": val}, is_public=(key in {"general", "shipping"})))
        else:
            existing.value = val if isinstance(val, dict) else {"value": val}
    await db.flush()
    await record_audit_log(
        db,
        action="update_settings",
        resource_type="store_setting",
        user_id=current_user.id,
        new_values=payload.settings,
        request=request,
    )
    res = await db.execute(select(StoreSetting))
    return ok_response(
        data={s.key: s.value for s in res.scalars().all()},
        message="Settings updated",
        request=request,
    )


@router.get("/reports/sales")
async def report_sales(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(
            func.date_trunc("month", Order.created_at).label("month"),
            func.coalesce(func.sum(Order.total_amount), 0).label("revenue"),
            func.count(Order.id).label("orders"),
        )
        .where(Order.deleted_at.is_(None), Order.status.notin_([OrderStatus.CANCELLED, OrderStatus.RETURNED]))
        .group_by("month")
        .order_by("month")
    )
    return ok_response(
        data=[
            {"month": row.month.strftime("%b %Y") if row.month else "", "revenue": float(row.revenue), "orders": row.orders}
            for row in res.all()
        ],
        message="Sales report retrieved",
        request=request,
    )


@router.get("/reports/orders")
async def report_orders(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Order.status, func.count(Order.id), func.coalesce(func.sum(Order.total_amount), 0))
        .where(Order.deleted_at.is_(None))
        .group_by(Order.status)
    )
    return ok_response(
        data=[{"status": s.value, "count": cnt, "total_amount": float(amt)} for s, cnt, amt in res.all()],
        message="Orders report retrieved",
        request=request,
    )


@router.get("/reports/products")
async def report_products(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Product.id, Product.sku, Product.name, Product.purchase_count, Product.rating, Product.stock_quantity)
        .where(Product.deleted_at.is_(None))
        .order_by(Product.purchase_count.desc())
        .limit(50)
    )
    return ok_response(
        data=[
            {"id": str(pid), "sku": sku, "name": name, "sold": sold, "rating": float(rating), "stock": stock}
            for pid, sku, name, sold, rating, stock in res.all()
        ],
        message="Product performance report retrieved",
        request=request,
    )


@router.get("/reports/customers")
async def report_customers(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(User.id, User.name, User.email, CustomerProfile.total_orders, CustomerProfile.total_spent)
        .join(CustomerProfile, User.id == CustomerProfile.user_id)
        .where(User.deleted_at.is_(None))
        .order_by(CustomerProfile.total_spent.desc())
        .limit(50)
    )
    return ok_response(
        data=[
            {"id": str(uid), "name": name, "email": email, "total_orders": orders, "total_spent": float(spent)}
            for uid, name, email, orders, spent in res.all()
        ],
        message="Customer report retrieved",
        request=request,
    )


@router.get("/reports/inventory")
async def report_inventory(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(
            func.count(Inventory.id),
            func.coalesce(func.sum(Inventory.available_quantity), 0),
            func.coalesce(func.sum(Inventory.reserved_quantity), 0),
            func.coalesce(func.sum(Inventory.damaged_quantity), 0),
        )
    )
    total_skus, avail, reserved, damaged = res.one()
    return ok_response(
        data={
            "total_skus": total_skus,
            "total_available": int(avail),
            "total_reserved": int(reserved),
            "total_damaged": int(damaged),
        },
        message="Inventory report retrieved",
        request=request,
    )


@router.get("/reports/delivery-performance")
async def report_delivery_performance(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(User.name, DeliveryProfile)
        .join(DeliveryProfile, User.id == DeliveryProfile.user_id)
        .where(User.deleted_at.is_(None))
    )
    return ok_response(
        data=[
            {
                "name": name,
                "employee_id": dp.employee_id,
                "total_deliveries": dp.total_deliveries,
                "successful_deliveries": dp.successful_deliveries,
                "failed_deliveries": dp.failed_deliveries,
                "rating": float(dp.rating),
            }
            for name, dp in res.all()
        ],
        message="Delivery performance report retrieved",
        request=request,
    )


@router.get("/reports/financial")
async def report_financial(
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    gross = (
        await db.execute(
            select(func.coalesce(func.sum(Order.total_amount), 0)).where(
                Order.deleted_at.is_(None), Order.status != OrderStatus.CANCELLED
            )
        )
    ).scalar_one()
    cod_collected = (
        await db.execute(
            select(func.coalesce(func.sum(Order.total_amount), 0)).where(
                Order.deleted_at.is_(None),
                Order.payment_method == PaymentMethod.COD,
                Order.payment_status == PaymentStatus.PAID,
            )
        )
    ).scalar_one()
    refunds = (
        await db.execute(select(func.coalesce(func.sum(Refund.amount), 0)))
    ).scalar_one()
    return ok_response(
        data={
            "gross_revenue": float(gross),
            "cod_collected": float(cod_collected),
            "total_refunded": float(refunds),
            "net_revenue": float(Decimal(gross) - Decimal(refunds)),
        },
        message="Financial report retrieved",
        request=request,
    )


@router.get("/audit-logs")
async def admin_audit_logs(
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    action: Optional[str] = Query(default=None),
    resource: Optional[str] = Query(default=None),
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if resource:
        stmt = stmt.where(AuditLog.resource_type == resource)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    res = await db.execute(stmt.order_by(AuditLog.created_at.desc()).offset((page - 1) * limit).limit(limit))
    data = [
        {
            "id": str(a.id),
            "user_id": str(a.user_id) if a.user_id else None,
            "action": a.action,
            "resource_type": a.resource_type,
            "resource_id": str(a.resource_id) if a.resource_id else None,
            "new_values": a.new_values,
            "request_id": a.request_id,
            "created_at": a.created_at,
        }
        for a in res.scalars().all()
    ]
    return ok_response(
        data=data,
        message="Audit logs retrieved",
        meta=build_pagination_meta(page, limit, total),
        request=request,
    )
