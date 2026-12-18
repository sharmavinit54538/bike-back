"""
Product reviews endpoints (verified purchase enforcement & moderation).
"""
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, NotFoundError, UnprocessableEntityError
from app.core.permissions import (
    require_any_user,
    require_customer,
    validate_resource_ownership,
)
from app.database.session import get_db
from app.models.catalog import Product
from app.models.enums import OrderStatus
from app.models.order import Order, OrderItem
from app.models.returns_reviews import Review, ReviewImage
from app.models.user import User
from app.schemas.common import build_pagination_meta, ok_response
from app.schemas.returns_reviews import CreateReviewRequest, UpdateReviewRequest
from app.utils.helpers import try_parse_uuid

router = APIRouter(tags=["Reviews"])


async def _resolve_product(db: AsyncSession, identifier: str) -> Product:
    uid = try_parse_uuid(identifier)
    stmt = select(Product).where(Product.deleted_at.is_(None))
    stmt = stmt.where(Product.id == uid if uid else Product.slug == identifier)
    p = (await db.execute(stmt)).scalar_one_or_none()
    if p is None:
        raise NotFoundError(message="Product not found", resource_type="product")
    return p


async def recalculate_product_rating(db: AsyncSession, product_id) -> None:
    avg_res = await db.execute(
        select(func.coalesce(func.avg(Review.rating), 0), func.count(Review.id)).where(
            Review.product_id == product_id,
            Review.deleted_at.is_(None),
            Review.is_approved.is_(True),
        )
    )
    avg_val, cnt = avg_res.one()
    prod = (await db.execute(select(Product).where(Product.id == product_id))).scalar_one_or_none()
    if prod is not None:
        prod.rating = round(float(avg_val or 0), 2)
        prod.review_count = int(cnt or 0)
        await db.flush()


@router.get("/products/{product_id}/reviews")
async def list_product_reviews(
    product_id: str,
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    rating: Optional[int] = Query(default=None, ge=1, le=5),
    verified_only: Optional[bool] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    prod = await _resolve_product(db, product_id)
    stmt = (
        select(Review)
        .options(selectinload(Review.user), selectinload(Review.images))
        .where(
            Review.product_id == prod.id,
            Review.deleted_at.is_(None),
            Review.is_approved.is_(True),
        )
    )
    if rating is not None:
        stmt = stmt.where(Review.rating == rating)
    if verified_only:
        stmt = stmt.where(Review.is_verified_purchase.is_(True))

    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    res = await db.execute(
        stmt.order_by(Review.created_at.desc()).offset((page - 1) * limit).limit(limit)
    )
    data = [
        {
            "id": str(r.id),
            "product_id": str(r.product_id),
            "user_id": str(r.user_id),
            "user_name": r.user.name if r.user else "Rider",
            "user_avatar": r.user.avatar_url if r.user else None,
            "rating": r.rating,
            "title": r.title,
            "comment": r.comment,
            "verified": r.is_verified_purchase,
            "helpful": r.helpful_count,
            "images": [img.url for img in r.images],
            "created_at": r.created_at,
        }
        for r in res.scalars().all()
    ]
    return ok_response(
        data=data,
        message="Product reviews retrieved",
        meta=build_pagination_meta(page, limit, total),
        request=request,
    )


@router.post("/products/{product_id}/reviews", status_code=201)
async def submit_product_review(
    product_id: str,
    payload: CreateReviewRequest,
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    prod = await _resolve_product(db, product_id)

    # Verify customer has a delivered order item for this product without an existing review
    eligible_res = await db.execute(
        select(OrderItem, Order)
        .join(Order, OrderItem.order_id == Order.id)
        .where(
            Order.user_id == current_user.id,
            Order.status == OrderStatus.DELIVERED,
            Order.deleted_at.is_(None),
            OrderItem.product_id == prod.id,
        )
        .order_by(Order.created_at.desc())
    )
    pairs = eligible_res.all()
    if not pairs:
        raise UnprocessableEntityError(
            message="Only verified purchasers with a delivered order can review this product",
            error_code="VERIFIED_PURCHASE_REQUIRED",
        )

    chosen_item: Optional[OrderItem] = None
    chosen_order: Optional[Order] = None
    for oi, ord_obj in pairs:
        dup = (
            await db.execute(
                select(Review).where(Review.order_item_id == oi.id, Review.deleted_at.is_(None))
            )
        ).scalar_one_or_none()
        if dup is None:
            chosen_item = oi
            chosen_order = ord_obj
            break

    if chosen_item is None or chosen_order is None:
        raise ConflictError(message="You have already reviewed this purchase")

    review = Review(
        product_id=prod.id,
        user_id=current_user.id,
        order_id=chosen_order.id,
        order_item_id=chosen_item.id,
        rating=payload.rating,
        title=payload.title,
        comment=payload.comment,
        is_verified_purchase=True,
        is_approved=False,
    )
    db.add(review)
    await db.flush()

    for idx, url in enumerate(payload.images):
        db.add(ReviewImage(review_id=review.id, url=url, display_order=idx))
    await db.flush()

    return ok_response(
        data={
            "id": str(review.id),
            "product_id": str(review.product_id),
            "rating": review.rating,
            "title": review.title,
            "comment": review.comment,
            "verified": review.is_verified_purchase,
            "is_approved": review.is_approved,
            "created_at": review.created_at,
        },
        message="Review submitted for moderation",
        request=request,
    )


@router.patch("/reviews/{review_id}")
async def update_review(
    review_id: str,
    payload: UpdateReviewRequest,
    request: Request,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    rid = try_parse_uuid(review_id)
    if not rid:
        raise NotFoundError(message="Review not found", resource_type="review")
    rev = (
        await db.execute(select(Review).where(Review.id == rid, Review.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if rev is None:
        raise NotFoundError(message="Review not found", resource_type="review")
    await validate_resource_ownership(rev.user_id, current_user, allow_admin=True)

    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(rev, k, v)
    await db.flush()
    await recalculate_product_rating(db, rev.product_id)
    return ok_response(
        data={"id": str(rev.id), "rating": rev.rating, "title": rev.title, "comment": rev.comment},
        message="Review updated",
        request=request,
    )


@router.delete("/reviews/{review_id}", status_code=204)
async def delete_review(
    review_id: str,
    current_user: User = Depends(require_any_user),
    db: AsyncSession = Depends(get_db),
):
    from datetime import datetime, timezone

    rid = try_parse_uuid(review_id)
    if not rid:
        raise NotFoundError(message="Review not found", resource_type="review")
    rev = (
        await db.execute(select(Review).where(Review.id == rid, Review.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if rev is None:
        raise NotFoundError(message="Review not found", resource_type="review")
    await validate_resource_ownership(rev.user_id, current_user, allow_admin=True)
    rev.deleted_at = datetime.now(timezone.utc)
    await db.flush()
    await recalculate_product_rating(db, rev.product_id)
    return Response(status_code=204)


@router.post("/reviews/{review_id}/helpful")
async def mark_review_helpful(
    review_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    rid = try_parse_uuid(review_id)
    if not rid:
        raise NotFoundError(message="Review not found", resource_type="review")
    rev = (
        await db.execute(select(Review).where(Review.id == rid, Review.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if rev is None:
        raise NotFoundError(message="Review not found", resource_type="review")
    rev.helpful_count += 1
    await db.flush()
    return ok_response(
        data={"id": str(rev.id), "helpful": rev.helpful_count},
        message="Marked review as helpful",
        request=request,
    )
