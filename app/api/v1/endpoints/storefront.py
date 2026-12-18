"""
Public storefront endpoints covering Banners, Offers/Coupons, CMS Pages, Contact, and Public Settings.
"""
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.database.session import get_db
from app.dependencies.auth import get_current_user_optional
from app.models.cart import Coupon
from app.models.content_system import Banner, CMSPage, ContactInquiry, StoreSetting
from app.models.enums import BannerPosition
from app.models.user import User
from app.schemas.admin import ContactInquiryCreate
from app.schemas.common import ok_response

router = APIRouter(tags=["Storefront & Content"])


@router.get("/banners")
async def list_public_banners(
    request: Request,
    position: Optional[BannerPosition] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    stmt = select(Banner).where(Banner.deleted_at.is_(None), Banner.is_active.is_(True))
    if position is not None:
        stmt = stmt.where(Banner.position == position)
    res = await db.execute(stmt.order_by(Banner.display_order, Banner.created_at.desc()))
    banners = [
        b
        for b in res.scalars().all()
        if (b.valid_from is None or b.valid_from <= now)
        and (b.valid_until is None or b.valid_until >= now)
    ]
    data = [
        {
            "id": str(b.id),
            "title": b.title,
            "subtitle": b.subtitle,
            "image_url": b.image_url,
            "mobile_image_url": b.mobile_image_url,
            "link_url": b.link_url,
            "link_text": b.link_text,
            "position": b.position.value,
            "display_order": b.display_order,
        }
        for b in banners
    ]
    return ok_response(data=data, message="Banners retrieved", request=request)


@router.get("/offers")
async def list_public_offers(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    res = await db.execute(
        select(Coupon)
        .where(
            Coupon.deleted_at.is_(None),
            Coupon.is_active.is_(True),
            Coupon.valid_from <= now,
            Coupon.valid_until >= now,
        )
        .order_by(Coupon.created_at.desc())
    )
    data = [
        {
            "id": str(c.id),
            "code": c.code,
            "description": c.description,
            "type": c.type.value,
            "value": float(c.value),
            "min_order_amount": float(c.min_order_amount),
            "max_discount_amount": (
                float(c.max_discount_amount) if c.max_discount_amount is not None else None
            ),
            "valid_until": c.valid_until,
        }
        for c in res.scalars().all()
    ]
    return ok_response(data=data, message="Active offers retrieved", request=request)


@router.get("/pages")
async def list_public_cms_pages(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(CMSPage)
        .where(CMSPage.deleted_at.is_(None), CMSPage.is_published.is_(True))
        .order_by(CMSPage.title)
    )
    data = [
        {
            "id": str(p.id),
            "title": p.title,
            "slug": p.slug,
            "excerpt": p.excerpt,
            "updated_at": p.updated_at,
        }
        for p in res.scalars().all()
    ]
    return ok_response(data=data, message="CMS pages retrieved", request=request)


@router.get("/pages/{slug}")
async def get_public_cms_page(
    slug: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    clean = slug.lstrip("/")
    res = await db.execute(
        select(CMSPage).where(
            CMSPage.deleted_at.is_(None),
            CMSPage.is_published.is_(True),
            CMSPage.slug.in_([clean, f"/{clean}"]),
        )
    )
    page = res.scalar_one_or_none()
    if page is None:
        raise NotFoundError(message="Page not found", resource_type="cms_page")
    return ok_response(
        data={
            "id": str(page.id),
            "title": page.title,
            "slug": page.slug,
            "content": page.content,
            "excerpt": page.excerpt,
            "meta_title": page.meta_title,
            "meta_description": page.meta_description,
            "updated_at": page.updated_at,
        },
        message="CMS page retrieved",
        request=request,
    )


@router.post("/contact", status_code=201)
async def submit_contact_inquiry(
    payload: ContactInquiryCreate,
    request: Request,
    current_user: Optional[User] = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_db),
):
    inquiry = ContactInquiry(
        user_id=current_user.id if current_user else None,
        name=payload.name.strip(),
        email=payload.email.lower().strip(),
        phone=payload.phone,
        subject=payload.subject.strip(),
        message=payload.message.strip(),
        status="open",
    )
    db.add(inquiry)
    await db.flush()
    return ok_response(
        data={
            "id": str(inquiry.id),
            "status": inquiry.status,
            "created_at": inquiry.created_at,
        },
        message="Message received! Our rider support team will reply shortly.",
        request=request,
    )


@router.get("/settings/public")
async def get_public_store_settings(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(StoreSetting).where(StoreSetting.is_public.is_(True)))
    data = {s.key: s.value for s in res.scalars().all()}
    return ok_response(data=data, message="Public settings retrieved", request=request)
