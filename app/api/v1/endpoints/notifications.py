"""
User notification endpoints (/api/v1/notifications).
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.core.permissions import require_any_user
from app.database.session import get_db
from app.models.content_system import Notification
from app.models.user import User
from app.schemas.common import build_pagination_meta, ok_response
from app.utils.helpers import try_parse_uuid

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("")
async def list_notifications(
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    unread_only: bool = Query(default=False),
    current_user: User = Depends(require_any_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Notification).where(Notification.user_id == current_user.id)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))

    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    res = await db.execute(
        stmt.order_by(Notification.created_at.desc()).offset((page - 1) * limit).limit(limit)
    )
    items = [
        {
            "id": str(n.id),
            "type": n.type.value,
            "title": n.title,
            "message": n.message,
            "read": n.is_read,
            "link": n.link_url,
            "created_at": n.created_at,
        }
        for n in res.scalars().all()
    ]
    return ok_response(
        data=items,
        message="Notifications retrieved",
        meta=build_pagination_meta(page, limit, total),
        request=request,
    )


@router.patch("/read-all")
async def mark_all_notifications_read(
    request: Request,
    current_user: User = Depends(require_any_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    await db.execute(
        update(Notification)
        .where(Notification.user_id == current_user.id, Notification.is_read.is_(False))
        .values(is_read=True, read_at=now)
    )
    return ok_response(message="All notifications marked as read", request=request)


@router.patch("/{notification_id}/read")
async def mark_notification_read(
    notification_id: str,
    request: Request,
    current_user: User = Depends(require_any_user),
    db: AsyncSession = Depends(get_db),
):
    nid = try_parse_uuid(notification_id)
    if not nid:
        raise NotFoundError(message="Notification not found", resource_type="notification")
    n = (
        await db.execute(
            select(Notification).where(
                Notification.id == nid, Notification.user_id == current_user.id
            )
        )
    ).scalar_one_or_none()
    if n is None:
        raise NotFoundError(message="Notification not found", resource_type="notification")
    n.is_read = True
    n.read_at = datetime.now(timezone.utc)
    await db.flush()
    return ok_response(
        data={"id": str(n.id), "read": n.is_read},
        message="Notification marked as read",
        request=request,
    )
