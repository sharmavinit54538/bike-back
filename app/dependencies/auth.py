"""
FastAPI authentication & session dependencies.
"""
from typing import Optional

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthenticationError
from app.core.security import decode_access_token
from app.database.session import get_db
from app.models.enums import UserStatus
from app.models.user import User
from app.utils.helpers import try_parse_uuid

bearer_scheme = HTTPBearer(auto_error=False)


async def _load_active_user_from_token(token: str, db: AsyncSession) -> User:
    try:
        payload = decode_access_token(token)
    except ValueError as exc:
        raise AuthenticationError(message=str(exc)) from exc

    user_id = try_parse_uuid(payload.get("sub", ""))
    if not user_id:
        raise AuthenticationError(message="Invalid token subject")

    result = await db.execute(
        select(User).where(User.id == user_id, User.deleted_at.is_(None))
    )
    user = result.scalar_one_or_none()
    if user is None:
        raise AuthenticationError(message="User account no longer exists")
    if user.status == UserStatus.BLOCKED:
        raise AuthenticationError(message="Account is blocked", error_code="ACCOUNT_BLOCKED")
    if user.status == UserStatus.INACTIVE:
        raise AuthenticationError(message="Account is inactive", error_code="ACCOUNT_INACTIVE")
    return user


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Require valid Bearer JWT access token and return active user."""
    if credentials is None or not credentials.credentials:
        raise AuthenticationError(message="Authentication credentials required")
    return await _load_active_user_from_token(credentials.credentials, db)


async def get_current_user_optional(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> Optional[User]:
    """Optional auth dependency for anonymous-capable routes (cart, catalog)."""
    if credentials is None or not credentials.credentials:
        return None
    try:
        return await _load_active_user_from_token(credentials.credentials, db)
    except AuthenticationError:
        return None


async def get_cart_session_id(
    request: Request,
    x_session_id: Optional[str] = Header(default=None, alias="X-Session-Id"),
) -> Optional[str]:
    """Resolve anonymous cart session ID from X-Session-Id header or cookie."""
    return x_session_id or request.cookies.get("motoparts_session_id")
