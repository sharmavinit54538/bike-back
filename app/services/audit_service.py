"""
Audit log recording helper for admin actions and sensitive operations.
"""
import uuid
from typing import Any, Optional

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.content_system import AuditLog
from app.utils.helpers import get_client_ip


async def record_audit_log(
    db: AsyncSession,
    *,
    action: str,
    resource_type: str,
    user_id: Optional[uuid.UUID] = None,
    resource_id: Optional[uuid.UUID] = None,
    old_values: Optional[dict[str, Any]] = None,
    new_values: Optional[dict[str, Any]] = None,
    request: Optional[Request] = None,
) -> AuditLog:
    """Persist an immutable audit log entry inside the current DB transaction."""
    ip_addr: Optional[str] = None
    user_agent: Optional[str] = None
    request_id: Optional[str] = None
    if request is not None:
        ip_addr = get_client_ip(request)
        user_agent = request.headers.get("User-Agent")
        request_id = getattr(request.state, "request_id", None)

    entry = AuditLog(
        user_id=user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        old_values=old_values,
        new_values=new_values,
        ip_address=ip_addr,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.add(entry)
    return entry
