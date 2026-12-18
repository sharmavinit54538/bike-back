"""
Customer profile, address CRUD, and pincode serviceability endpoints.
"""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import STANDARD_SHIPPING_COST
from app.core.exceptions import NotFoundError
from app.core.permissions import require_customer
from app.database.session import get_db
from app.models.content_system import ServiceablePostcode, ShippingZone
from app.models.user import Address, CustomerProfile, User
from app.schemas.common import ok_response
from app.schemas.customer import (
    AddressCreate,
    AddressUpdate,
    CustomerProfileUpdate,
    ServiceabilityCheckRequest,
)
from app.utils.helpers import normalize_indian_phone, try_parse_uuid

router = APIRouter(tags=["Customers & Addresses"])


def _serialize_address(addr: Address) -> dict[str, Any]:
    return {
        "id": str(addr.id),
        "user_id": str(addr.user_id),
        "type": addr.type.value,
        "name": addr.name,
        "phone": addr.phone,
        "address_line_1": addr.address_line_1,
        "address_line_2": addr.address_line_2,
        "landmark": addr.landmark,
        "city": addr.city,
        "district": addr.district,
        "state": addr.state,
        "country": addr.country,
        "pincode": addr.pincode,
        "latitude": float(addr.latitude) if addr.latitude is not None else None,
        "longitude": float(addr.longitude) if addr.longitude is not None else None,
        "is_default": addr.is_default,
        "delivery_instructions": addr.delivery_instructions,
        "is_serviceable": addr.is_serviceable,
        "created_at": addr.created_at,
        "updated_at": addr.updated_at,
    }


async def check_pincode_serviceability(
    db: AsyncSession, pincode: str
) -> dict[str, Any]:
    """Lookup pincode in serviceable_postcodes and shipping_zones."""
    pc_res = await db.execute(
        select(ServiceablePostcode).where(ServiceablePostcode.pincode == pincode)
    )
    pc = pc_res.scalar_one_or_none()
    if pc is not None:
        shipping_cost = float(STANDARD_SHIPPING_COST)
        if pc.shipping_zone_id:
            z_res = await db.execute(
                select(ShippingZone).where(ShippingZone.id == pc.shipping_zone_id)
            )
            zone = z_res.scalar_one_or_none()
            if zone is not None:
                shipping_cost = float(zone.base_shipping_cost)
        return {
            "pincode": pincode,
            "serviceable": pc.is_serviceable,
            "city": pc.city,
            "state": pc.state,
            "delivery_days": pc.delivery_days_min,
            "delivery_days_max": pc.delivery_days_max,
            "shipping_cost": shipping_cost,
            "cod_available": pc.cod_available,
        }

    # Check zone-level pincode or prefix match
    zones_res = await db.execute(
        select(ShippingZone)
        .where(ShippingZone.is_active.is_(True))
        .order_by(ShippingZone.priority.desc())
    )
    zones = zones_res.scalars().all()
    for z in zones:
        pins = z.pincodes or []
        if pincode in pins or any(pincode.startswith(p) for p in pins if p):
            return {
                "pincode": pincode,
                "serviceable": True,
                "city": (z.cities or [None])[0],
                "state": (z.states or [None])[0],
                "delivery_days": z.estimated_days_min,
                "delivery_days_max": z.estimated_days_max,
                "shipping_cost": float(z.base_shipping_cost),
                "cod_available": z.cod_available,
            }

    # Fallback: default pan-India standard serviceability if zones exist with empty pincode restriction
    for z in zones:
        if not z.pincodes:
            return {
                "pincode": pincode,
                "serviceable": True,
                "city": None,
                "state": None,
                "delivery_days": z.estimated_days_min,
                "delivery_days_max": z.estimated_days_max,
                "shipping_cost": float(z.base_shipping_cost),
                "cod_available": z.cod_available,
            }

    return {
        "pincode": pincode,
        "serviceable": True,
        "city": None,
        "state": None,
        "delivery_days": 4,
        "delivery_days_max": 6,
        "shipping_cost": float(Decimal("99.00")),
        "cod_available": True,
    }


@router.get("/customers/me")
async def get_my_profile(
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    cp_res = await db.execute(
        select(CustomerProfile).where(CustomerProfile.user_id == current_user.id)
    )
    cp = cp_res.scalar_one_or_none()
    data = {
        "id": str(current_user.id),
        "email": current_user.email,
        "name": current_user.name,
        "phone": current_user.phone,
        "avatar_url": current_user.avatar_url,
        "email_verified": current_user.email_verified,
        "created_at": current_user.created_at,
        "last_login_at": current_user.last_login_at,
        "total_orders": cp.total_orders if cp else 0,
        "total_spent": float(cp.total_spent) if cp else 0.0,
        "referral_code": cp.referral_code if cp else None,
    }
    return ok_response(data=data, message="Profile retrieved", request=request)


@router.patch("/customers/me")
async def update_my_profile(
    payload: CustomerProfileUpdate,
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    if payload.name is not None:
        current_user.name = payload.name.strip()
    if payload.phone is not None:
        current_user.phone = normalize_indian_phone(payload.phone)
    if payload.avatar_url is not None:
        current_user.avatar_url = payload.avatar_url
    await db.flush()
    return ok_response(
        data={
            "id": str(current_user.id),
            "email": current_user.email,
            "name": current_user.name,
            "phone": current_user.phone,
            "avatar_url": current_user.avatar_url,
            "email_verified": current_user.email_verified,
            "created_at": current_user.created_at,
            "last_login_at": current_user.last_login_at,
        },
        message="Profile updated",
        request=request,
    )


@router.get("/customers/me/addresses")
async def list_addresses(
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Address)
        .where(Address.user_id == current_user.id, Address.deleted_at.is_(None))
        .order_by(Address.is_default.desc(), Address.created_at.desc())
    )
    rows = res.scalars().all()
    return ok_response(
        data=[_serialize_address(a) for a in rows],
        message="Addresses retrieved",
        request=request,
    )


@router.post("/customers/me/addresses", status_code=201)
async def create_address(
    payload: AddressCreate,
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    existing_res = await db.execute(
        select(Address).where(Address.user_id == current_user.id, Address.deleted_at.is_(None))
    )
    existing = existing_res.scalars().all()
    make_default = payload.is_default or len(existing) == 0

    if make_default:
        await db.execute(
            update(Address)
            .where(
                Address.user_id == current_user.id,
                Address.deleted_at.is_(None),
                Address.is_default.is_(True),
            )
            .values(is_default=False)
        )

    serv = await check_pincode_serviceability(db, payload.pincode)
    addr = Address(
        user_id=current_user.id,
        type=payload.type,
        name=payload.name.strip(),
        phone=normalize_indian_phone(payload.phone),
        address_line_1=payload.address_line_1.strip(),
        address_line_2=payload.address_line_2.strip() if payload.address_line_2 else None,
        landmark=payload.landmark.strip() if payload.landmark else None,
        city=payload.city.strip(),
        district=payload.district.strip() if payload.district else None,
        state=payload.state.strip(),
        country=payload.country.strip(),
        pincode=payload.pincode,
        latitude=payload.latitude,
        longitude=payload.longitude,
        is_default=make_default,
        delivery_instructions=payload.delivery_instructions,
        is_serviceable=serv["serviceable"],
        serviceability_checked_at=datetime.now(timezone.utc),
    )
    db.add(addr)
    await db.flush()
    await db.refresh(addr)
    return ok_response(data=_serialize_address(addr), message="Address created", request=request)


@router.patch("/customers/me/addresses/{address_id}")
async def update_address(
    address_id: str,
    payload: AddressUpdate,
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    addr_uuid = try_parse_uuid(address_id)
    if not addr_uuid:
        raise NotFoundError(message="Address not found", resource_type="address")
    res = await db.execute(
        select(Address).where(
            Address.id == addr_uuid,
            Address.user_id == current_user.id,
            Address.deleted_at.is_(None),
        )
    )
    addr = res.scalar_one_or_none()
    if addr is None:
        raise NotFoundError(message="Address not found", resource_type="address")

    if payload.is_default:
        await db.execute(
            update(Address)
            .where(
                Address.user_id == current_user.id,
                Address.deleted_at.is_(None),
                Address.id != addr.id,
                Address.is_default.is_(True),
            )
            .values(is_default=False)
        )

    for field, val in payload.model_dump(exclude_unset=True).items():
        if field == "phone" and val is not None:
            val = normalize_indian_phone(val)
        setattr(addr, field, val)

    if payload.pincode is not None:
        serv = await check_pincode_serviceability(db, payload.pincode)
        addr.is_serviceable = serv["serviceable"]
        addr.serviceability_checked_at = datetime.now(timezone.utc)

    await db.flush()
    await db.refresh(addr)
    return ok_response(data=_serialize_address(addr), message="Address updated", request=request)


@router.delete("/customers/me/addresses/{address_id}", status_code=204)
async def delete_address(
    address_id: str,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    addr_uuid = try_parse_uuid(address_id)
    if not addr_uuid:
        raise NotFoundError(message="Address not found", resource_type="address")
    res = await db.execute(
        select(Address).where(
            Address.id == addr_uuid,
            Address.user_id == current_user.id,
            Address.deleted_at.is_(None),
        )
    )
    addr = res.scalar_one_or_none()
    if addr is None:
        raise NotFoundError(message="Address not found", resource_type="address")

    was_default = addr.is_default
    addr.deleted_at = datetime.now(timezone.utc)
    addr.is_default = False
    await db.flush()

    if was_default:
        next_res = await db.execute(
            select(Address)
            .where(Address.user_id == current_user.id, Address.deleted_at.is_(None))
            .order_by(Address.created_at.desc())
            .limit(1)
        )
        next_addr = next_res.scalar_one_or_none()
        if next_addr:
            next_addr.is_default = True
            await db.flush()
    return Response(status_code=204)


@router.patch("/customers/me/addresses/{address_id}/default")
async def set_default_address(
    address_id: str,
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    addr_uuid = try_parse_uuid(address_id)
    if not addr_uuid:
        raise NotFoundError(message="Address not found", resource_type="address")
    res = await db.execute(
        select(Address).where(
            Address.id == addr_uuid,
            Address.user_id == current_user.id,
            Address.deleted_at.is_(None),
        )
    )
    addr = res.scalar_one_or_none()
    if addr is None:
        raise NotFoundError(message="Address not found", resource_type="address")

    await db.execute(
        update(Address)
        .where(
            Address.user_id == current_user.id,
            Address.deleted_at.is_(None),
            Address.is_default.is_(True),
        )
        .values(is_default=False)
    )
    addr.is_default = True
    await db.flush()
    await db.refresh(addr)
    return ok_response(
        data=_serialize_address(addr), message="Default address updated", request=request
    )


@router.post("/addresses/validate-serviceability")
async def validate_serviceability(
    payload: ServiceabilityCheckRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    data = await check_pincode_serviceability(db, payload.pincode)
    return ok_response(data=data, message="Serviceability checked", request=request)
