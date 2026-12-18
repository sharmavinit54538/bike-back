"""
Background Celery tasks for async email, inventory reservation cleanup, alerts, and reporting.
"""
import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import delete, select, text

from app.database.session import get_db_context
from app.models.catalog import Product
from app.models.content_system import Notification
from app.models.enums import NotificationType, UserRole
from app.models.inventory import Inventory, InventoryReservation
from app.models.user import OTPChallenge, RefreshSession, User
from app.services.email_service import send_email
from app.services.inventory_service import release_reservations_for_reference
from app.workers.celery_app import celery_app


def _run_async(coro):
    return asyncio.run(coro)


@celery_app.task(name="app.workers.tasks.send_email_task", bind=True, max_retries=5)
def send_email_task(
    self,
    to_email: str,
    subject: str,
    template_name: str,
    variables: Optional[dict[str, Any]] = None,
    to_name: Optional[str] = None,
) -> str:
    async def _run() -> str:
        async with get_db_context() as db:
            log = await send_email(
                db,
                to_email=to_email,
                subject=subject,
                template_name=template_name,
                variables=variables,
                to_name=to_name,
            )
            return log.status

    try:
        return _run_async(_run())
    except Exception as exc:
        raise self.retry(exc=exc, countdown=min(3600, 60 * (2**self.request.retries)))


@celery_app.task(name="app.workers.tasks.release_expired_reservations_task")
def release_expired_reservations_task() -> int:
    async def _run() -> int:
        now = datetime.now(timezone.utc)
        released_refs = 0
        async with get_db_context() as db:
            res = await db.execute(
                select(InventoryReservation.reference_type, InventoryReservation.reference_id)
                .where(
                    InventoryReservation.fulfilled_at.is_(None),
                    InventoryReservation.released_at.is_(None),
                    InventoryReservation.expires_at <= now,
                )
                .distinct()
            )
            for ref_type, ref_id in res.all():
                released_refs += await release_reservations_for_reference(
                    db, reference_type=ref_type, reference_id=ref_id, reason="expired"
                )
        return released_refs

    return _run_async(_run())


@celery_app.task(name="app.workers.tasks.low_stock_check_task")
def low_stock_check_task() -> int:
    async def _run() -> int:
        async with get_db_context() as db:
            items = (
                await db.execute(
                    select(Inventory, Product)
                    .join(Product, Inventory.product_id == Product.id)
                    .where(
                        Product.deleted_at.is_(None),
                        Inventory.available_quantity <= Inventory.reorder_point,
                    )
                )
            ).all()
            if not items:
                return 0
            admins = (
                await db.execute(
                    select(User).where(User.role == UserRole.ADMIN, User.deleted_at.is_(None))
                )
            ).scalars().all()
            for admin in admins:
                db.add(
                    Notification(
                        user_id=admin.id,
                        type=NotificationType.SYSTEM,
                        title=f"Low Stock Alert ({len(items)} SKUs)",
                        message=f"{len(items)} product(s) have reached or dropped below reorder threshold.",
                        link_url="/admin/inventory",
                    )
                )
            return len(items)

    return _run_async(_run())


@celery_app.task(name="app.workers.tasks.cleanup_expired_auth_records_task")
def cleanup_expired_auth_records_task() -> dict[str, int]:
    async def _run() -> dict[str, int]:
        cutoff = datetime.now(timezone.utc) - timedelta(days=1)
        async with get_db_context() as db:
            r1 = await db.execute(delete(OTPChallenge).where(OTPChallenge.expires_at < cutoff))
            r2 = await db.execute(delete(RefreshSession).where(RefreshSession.expires_at < cutoff))
            return {"otp_deleted": r1.rowcount or 0, "sessions_deleted": r2.rowcount or 0}

    return _run_async(_run())


@celery_app.task(name="app.workers.tasks.refresh_materialized_views_task")
def refresh_materialized_views_task() -> bool:
    async def _run() -> bool:
        async with get_db_context() as db:
            await db.execute(text("REFRESH MATERIALIZED VIEW CONCURRENTLY mv_daily_sales"))
            await db.execute(text("REFRESH MATERIALIZED VIEW CONCURRENTLY mv_product_performance"))
        return True

    return _run_async(_run())
