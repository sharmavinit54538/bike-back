"""
Authentication API endpoints (/api/v1/auth).
"""
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.database.session import get_db
from app.dependencies.auth import get_cart_session_id, get_current_user
from app.models.enums import UserRole
from app.models.user import DeliveryProfile, RefreshSession, User
from app.schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LogoutRequest,
    PasswordLoginRequest,
    RefreshTokenRequest,
    ResendOTPRequest,
    ResetPasswordRequest,
    SendOTPRequest,
    VerifyOTPRequest,
)
from app.schemas.common import ok_response
from app.services import auth_service
from app.utils.helpers import try_parse_uuid

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/send-otp")
async def send_otp(
    payload: SendOTPRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    data = await auth_service.send_customer_otp(db, payload.email, request)
    return ok_response(data=data, message="OTP sent to email", request=request)


@router.post("/verify-otp")
async def verify_otp(
    payload: VerifyOTPRequest,
    request: Request,
    session_id: Optional[str] = Depends(get_cart_session_id),
    db: AsyncSession = Depends(get_db),
):
    data = await auth_service.verify_customer_otp(
        db,
        email=payload.email,
        otp=payload.otp,
        challenge_id=payload.challenge_id,
        request=request,
        session_id=session_id,
    )
    return ok_response(data=data, message="Authentication successful", request=request)


@router.post("/resend-otp")
async def resend_otp(
    payload: ResendOTPRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    data = await auth_service.resend_customer_otp(
        db, email=payload.email, challenge_id=payload.challenge_id, request=request
    )
    return ok_response(data=data, message="OTP resent", request=request)


@router.post("/admin/login")
async def admin_login(
    payload: PasswordLoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    data = await auth_service.staff_password_login(
        db, payload.email, payload.password, UserRole.ADMIN, request
    )
    return ok_response(data=data, message="Admin login successful", request=request)


@router.post("/delivery/login")
async def delivery_login(
    payload: PasswordLoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    data = await auth_service.staff_password_login(
        db, payload.email, payload.password, UserRole.DELIVERY, request
    )
    return ok_response(data=data, message="Delivery login successful", request=request)


@router.post("/refresh")
async def refresh_token(
    payload: RefreshTokenRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    data = await auth_service.rotate_refresh_token(db, payload.refresh_token, request)
    return ok_response(data=data, message="Token refreshed", request=request)


@router.post("/logout")
async def logout(
    payload: LogoutRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await auth_service.logout_session(db, current_user, payload.refresh_token)
    return ok_response(message="Logged out successfully", request=request)


@router.post("/logout-all")
async def logout_all(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await auth_service.logout_all_sessions(db, current_user)
    return ok_response(message="All sessions revoked", request=request)


@router.get("/me")
async def get_me(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    dp = None
    if current_user.role == UserRole.DELIVERY:
        dp_res = await db.execute(
            select(DeliveryProfile).where(DeliveryProfile.user_id == current_user.id)
        )
        dp = dp_res.scalar_one_or_none()
    return ok_response(
        data=auth_service.serialize_user(current_user, delivery_profile=dp),
        message="User profile retrieved",
        request=request,
    )


@router.get("/sessions")
async def list_sessions(
    request: Request,
    current_user: User = Depends(get_current_user),
    authorization: Optional[str] = Header(default=None),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    res = await db.execute(
        select(RefreshSession)
        .where(
            RefreshSession.user_id == current_user.id,
            RefreshSession.revoked_at.is_(None),
            RefreshSession.expires_at > now,
        )
        .order_by(RefreshSession.created_at.desc())
    )
    sessions = res.scalars().all()
    data = [
        {
            "id": str(s.id),
            "device_info": (s.device_info or {}).get("user_agent", "Unknown device"),
            "ip_address": str(s.ip_address) if s.ip_address else None,
            "created_at": s.created_at,
            "last_activity_at": s.last_used_at or s.created_at,
            "expires_at": s.expires_at,
        }
        for s in sessions
    ]
    return ok_response(data=data, message="Active sessions retrieved", request=request)


@router.delete("/sessions/{session_id}")
async def revoke_session(
    session_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    sid = try_parse_uuid(session_id)
    if not sid:
        raise NotFoundError(message="Session not found", resource_type="session")
    res = await db.execute(
        select(RefreshSession).where(
            RefreshSession.id == sid,
            RefreshSession.user_id == current_user.id,
            RefreshSession.revoked_at.is_(None),
        )
    )
    sess = res.scalar_one_or_none()
    if sess is None:
        raise NotFoundError(message="Session not found", resource_type="session")
    sess.revoked_at = datetime.now(timezone.utc)
    return ok_response(message="Session revoked", request=request)


@router.post("/forgot-password")
async def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    await auth_service.request_password_reset(db, payload.email, payload.role, request)
    return ok_response(
        message="If the account exists, a password reset link has been sent",
        request=request,
    )


@router.post("/reset-password")
async def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    await auth_service.confirm_password_reset(db, payload.token, payload.password)
    return ok_response(message="Password reset successful", request=request)


@router.patch("/change-password")
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await auth_service.change_staff_password(
        db, current_user, payload.current_password, payload.new_password
    )
    return ok_response(message="Password changed successfully", request=request)
