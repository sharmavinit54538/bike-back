"""
Authentication service: Email OTP, password login with lockout, JWT rotation, and password resets.
"""
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import (
    AuthenticationError,
    NotFoundError,
    OTPExpiredError,
    OTPInvalidError,
    OTPMaxAttemptsError,
    OTPResendCooldownError,
    ValidationError,
)
from app.core.permissions import Role, get_permissions_for_role
from app.core.security import (
    create_password_reset_token,
    create_token_pair,
    decode_refresh_token,
    hash_password,
    hash_refresh_token,
    otp_manager,
    verify_password,
    verify_password_reset_token,
)
from app.middleware.rate_limit import check_rate_limit
from app.models.cart import Cart, CartItem
from app.models.enums import OTPPurpose, UserRole, UserStatus
from app.models.user import (
    CustomerProfile,
    DeliveryProfile,
    OTPChallenge,
    PasswordResetToken,
    RefreshSession,
    User,
)
from app.services.audit_service import record_audit_log
from app.services.email_service import send_email
from app.utils.helpers import get_client_ip, normalize_email, try_parse_uuid


def validate_password_strength(password: str) -> None:
    """Enforce strong password policy for admin/delivery accounts."""
    if len(password) < 8:
        raise ValidationError(message="Password must be at least 8 characters long")
    if not any(c.isupper() for c in password):
        raise ValidationError(message="Password must contain at least one uppercase letter")
    if not any(c.islower() for c in password):
        raise ValidationError(message="Password must contain at least one lowercase letter")
    if not any(c.isdigit() for c in password):
        raise ValidationError(message="Password must contain at least one digit")


def serialize_user(user: User, delivery_profile: Optional[DeliveryProfile] = None) -> dict[str, Any]:
    """Serialize User ORM entity into API-ready dictionary."""
    data: dict[str, Any] = {
        "id": str(user.id),
        "email": user.email,
        "name": user.name,
        "phone": user.phone,
        "role": user.role.value,
        "status": user.status.value,
        "email_verified": user.email_verified,
        "avatar_url": user.avatar_url,
        "created_at": user.created_at,
        "last_login_at": user.last_login_at,
    }
    if user.role == UserRole.ADMIN:
        data["permissions"] = sorted(p.value for p in get_permissions_for_role(Role.ADMIN))
    if user.role == UserRole.DELIVERY and delivery_profile is not None:
        data["delivery_profile"] = {
            "id": str(delivery_profile.user_id),
            "employee_id": delivery_profile.employee_id,
            "phone": delivery_profile.phone,
            "vehicle_type": delivery_profile.vehicle_type,
            "vehicle_number": delivery_profile.vehicle_number,
            "is_available": delivery_profile.is_available,
        }
    return data


async def _merge_anonymous_cart(
    db: AsyncSession, user_id: uuid.UUID, session_id: Optional[str]
) -> None:
    """Merge anonymous session cart into authenticated user's cart on login."""
    if not session_id:
        return
    anon_res = await db.execute(select(Cart).where(Cart.session_id == session_id))
    anon_cart = anon_res.scalar_one_or_none()
    if anon_cart is None:
        return

    user_res = await db.execute(select(Cart).where(Cart.user_id == user_id))
    user_cart = user_res.scalar_one_or_none()

    if user_cart is None:
        anon_cart.user_id = user_id
        anon_cart.session_id = None
        await db.flush()
        return

    anon_items_res = await db.execute(select(CartItem).where(CartItem.cart_id == anon_cart.id))
    anon_items = list(anon_items_res.scalars().all())
    if anon_items:
        user_items_res = await db.execute(select(CartItem).where(CartItem.cart_id == user_cart.id))
        user_items_map = {item.product_id: item for item in user_items_res.scalars().all()}
        for item in anon_items:
            if item.product_id in user_items_map:
                user_items_map[item.product_id].quantity += item.quantity
            else:
                db.add(
                    CartItem(
                        cart_id=user_cart.id,
                        product_id=item.product_id,
                        quantity=item.quantity,
                        price_at_add=item.price_at_add,
                        selected_variant=item.selected_variant,
                    )
                )
    if anon_cart.coupon_id and not user_cart.coupon_id:
        user_cart.coupon_id = anon_cart.coupon_id
    await db.delete(anon_cart)
    await db.flush()


async def _issue_session_tokens(
    db: AsyncSession,
    user: User,
    request: Request,
    delivery_profile: Optional[DeliveryProfile] = None,
) -> dict[str, Any]:
    """Create RefreshSession and signed RS256 access/refresh JWT pair."""
    session_uuid = uuid.uuid4()
    access_token, refresh_token = create_token_pair(
        user_id=str(user.id),
        role=user.role.value,
        session_id=str(session_uuid),
        additional_claims={"email": user.email},
    )
    now = datetime.now(timezone.utc)
    ua = request.headers.get("User-Agent", "")
    session = RefreshSession(
        id=session_uuid,
        user_id=user.id,
        token_hash=hash_refresh_token(refresh_token),
        device_info={"user_agent": ua[:250]} if ua else None,
        ip_address=get_client_ip(request),
        user_agent=ua,
        expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        last_used_at=now,
    )
    db.add(session)
    await db.flush()
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        "user": serialize_user(user, delivery_profile),
    }


async def send_customer_otp(
    db: AsyncSession, email: str, request: Request
) -> dict[str, Any]:
    """Create hashed OTP challenge with rate limits and cooldown enforcement."""
    email_norm = normalize_email(email)
    client_ip = get_client_ip(request)

    await check_rate_limit(
        f"send_otp:email:{email_norm}",
        settings.OTP_RATE_LIMIT_PER_EMAIL,
        3600,
    )
    await check_rate_limit(
        f"send_otp:ip:{client_ip}",
        settings.OTP_RATE_LIMIT_PER_IP,
        3600,
    )

    now = datetime.now(timezone.utc)
    recent_res = await db.execute(
        select(OTPChallenge)
        .where(
            OTPChallenge.email_normalized == email_norm,
            OTPChallenge.purpose == OTPPurpose.CUSTOMER_LOGIN,
            OTPChallenge.consumed_at.is_(None),
        )
        .order_by(OTPChallenge.created_at.desc())
        .limit(1)
    )
    recent = recent_res.scalar_one_or_none()
    if recent is not None:
        elapsed = (now - recent.created_at).total_seconds()
        if elapsed < settings.OTP_RESEND_SECONDS:
            retry_after = max(1, int(settings.OTP_RESEND_SECONDS - elapsed))
            raise OTPResendCooldownError(retry_after=retry_after)

    challenge_id = uuid.uuid4()
    otp_code = otp_manager.generate_otp()
    otp_hash = otp_manager.hash_otp(otp_code, str(challenge_id))

    challenge = OTPChallenge(
        id=challenge_id,
        email=email.strip(),
        otp_hash=otp_hash,
        purpose=OTPPurpose.CUSTOMER_LOGIN,
        attempts=0,
        max_attempts=settings.OTP_MAX_ATTEMPTS,
        expires_at=now + timedelta(seconds=settings.OTP_EXPIRE_SECONDS),
        ip_address=client_ip,
        user_agent=request.headers.get("User-Agent"),
    )
    db.add(challenge)
    await db.flush()

    await send_email(
        db,
        to_email=email_norm,
        subject="Your MotoParts Login Verification Code",
        template_name="otp_login",
        variables={
            "otp": otp_code,
            "expires_minutes": settings.OTP_EXPIRE_SECONDS // 60,
        },
    )

    payload: dict[str, Any] = {
        "challenge_id": str(challenge_id),
        "expires_in_seconds": settings.OTP_EXPIRE_SECONDS,
        "resend_after_seconds": settings.OTP_RESEND_SECONDS,
    }
    if settings.is_development and settings.APP_DEBUG and not settings.SMTP_ENABLED:
        # Expose OTP in dev debug mode only when SMTP is disabled for local DX/testing
        payload["dev_otp"] = otp_code
    return payload


async def verify_customer_otp(
    db: AsyncSession,
    email: str,
    otp: str,
    challenge_id: str,
    request: Request,
    session_id: Optional[str] = None,
) -> dict[str, Any]:
    """Verify customer OTP challenge, create account if first login, and issue JWTs."""
    email_norm = normalize_email(email)
    ch_uuid = try_parse_uuid(challenge_id)
    if not ch_uuid:
        raise OTPInvalidError(message="Invalid OTP challenge ID")

    res = await db.execute(
        select(OTPChallenge).where(
            OTPChallenge.id == ch_uuid,
            OTPChallenge.email_normalized == email_norm,
            OTPChallenge.purpose == OTPPurpose.CUSTOMER_LOGIN,
        )
    )
    challenge = res.scalar_one_or_none()
    if challenge is None or challenge.consumed_at is not None:
        raise OTPInvalidError(message="Invalid or already used OTP challenge")

    now = datetime.now(timezone.utc)
    if challenge.expires_at <= now:
        raise OTPExpiredError()

    if challenge.attempts >= challenge.max_attempts:
        challenge.consumed_at = now
        await db.commit()
        raise OTPMaxAttemptsError()

    challenge.attempts += 1
    if not otp_manager.verify_otp(otp, str(challenge.id), challenge.otp_hash):
        remaining = max(0, challenge.max_attempts - challenge.attempts)
        if remaining == 0:
            challenge.consumed_at = now
            await db.commit()
            raise OTPMaxAttemptsError()
        await db.commit()
        raise OTPInvalidError(attempts_remaining=remaining)

    challenge.consumed_at = now
    await db.execute(
        update(OTPChallenge)
        .where(
            OTPChallenge.email_normalized == email_norm,
            OTPChallenge.purpose == OTPPurpose.CUSTOMER_LOGIN,
            OTPChallenge.consumed_at.is_(None),
            OTPChallenge.id != challenge.id,
        )
        .values(consumed_at=now)
    )

    user_res = await db.execute(
        select(User).where(User.email_normalized == email_norm, User.deleted_at.is_(None))
    )
    user = user_res.scalar_one_or_none()
    is_new_customer = False

    if user is None:
        is_new_customer = True
        default_name = email_norm.split("@")[0].replace(".", " ").title()[:100]
        user = User(
            email=email_norm,
            role=UserRole.CUSTOMER,
            status=UserStatus.ACTIVE,
            email_verified=True,
            name=default_name or "Customer",
            last_login_at=now,
        )
        db.add(user)
        await db.flush()
        profile = CustomerProfile(
            user_id=user.id,
            referral_code=f"MP{secrets.token_hex(4).upper()}",
        )
        db.add(profile)
        await send_email(
            db,
            to_email=user.email,
            to_name=user.name,
            subject="Welcome to MotoParts India!",
            template_name="welcome",
            variables={"name": user.name},
        )
    else:
        if user.role != UserRole.CUSTOMER:
            raise AuthenticationError(message="Please use the staff login endpoint for this account")
        if user.status == UserStatus.BLOCKED:
            raise AuthenticationError(message="Account is blocked", error_code="ACCOUNT_BLOCKED")
        user.email_verified = True
        user.last_login_at = now
        user.failed_login_attempts = 0

    await _merge_anonymous_cart(db, user.id, session_id)
    token_bundle = await _issue_session_tokens(db, user, request)
    token_bundle["is_new_customer"] = is_new_customer
    await record_audit_log(
        db,
        action="customer_login",
        resource_type="user",
        user_id=user.id,
        resource_id=user.id,
        request=request,
    )
    return token_bundle


async def resend_customer_otp(
    db: AsyncSession, email: str, challenge_id: str, request: Request
) -> dict[str, Any]:
    """Regenerate OTP on an active challenge respecting cooldown."""
    email_norm = normalize_email(email)
    ch_uuid = try_parse_uuid(challenge_id)
    if not ch_uuid:
        raise OTPInvalidError(message="Invalid OTP challenge ID")

    res = await db.execute(
        select(OTPChallenge).where(
            OTPChallenge.id == ch_uuid,
            OTPChallenge.email_normalized == email_norm,
            OTPChallenge.consumed_at.is_(None),
        )
    )
    challenge = res.scalar_one_or_none()
    if challenge is None:
        raise OTPInvalidError(message="Active OTP challenge not found")

    now = datetime.now(timezone.utc)
    elapsed = (now - challenge.created_at).total_seconds()
    if elapsed < settings.OTP_RESEND_SECONDS:
        retry_after = max(1, int(settings.OTP_RESEND_SECONDS - elapsed))
        raise OTPResendCooldownError(retry_after=retry_after)

    otp_code = otp_manager.generate_otp()
    challenge.otp_hash = otp_manager.hash_otp(otp_code, str(challenge.id))
    challenge.expires_at = now + timedelta(seconds=settings.OTP_EXPIRE_SECONDS)
    challenge.attempts = 0
    challenge.created_at = now
    await db.flush()

    await send_email(
        db,
        to_email=email_norm,
        subject="Your MotoParts Verification Code (Resent)",
        template_name="otp_login",
        variables={
            "otp": otp_code,
            "expires_minutes": settings.OTP_EXPIRE_SECONDS // 60,
        },
    )

    payload: dict[str, Any] = {
        "challenge_id": str(challenge.id),
        "expires_in_seconds": settings.OTP_EXPIRE_SECONDS,
        "resend_after_seconds": settings.OTP_RESEND_SECONDS,
    }
    if settings.is_development and settings.APP_DEBUG and not settings.SMTP_ENABLED:
        payload["dev_otp"] = otp_code
    return payload


async def staff_password_login(
    db: AsyncSession,
    email: str,
    password: str,
    expected_role: UserRole,
    request: Request,
) -> dict[str, Any]:
    """Authenticate Admin or Delivery personnel with password and lockout protection."""
    email_norm = normalize_email(email)
    client_ip = get_client_ip(request)
    await check_rate_limit(f"login:{expected_role.value}:{email_norm}", settings.RATE_LIMIT_AUTH_LOGIN, 900)
    await check_rate_limit(f"login_ip:{client_ip}", settings.RATE_LIMIT_AUTH_LOGIN * 2, 900)

    res = await db.execute(
        select(User).where(
            User.email_normalized == email_norm,
            User.role == expected_role,
            User.deleted_at.is_(None),
        )
    )
    user = res.scalar_one_or_none()
    if user is None or not user.password_hash:
        raise AuthenticationError(message="Invalid credentials")

    now = datetime.now(timezone.utc)
    if user.locked_until and user.locked_until > now:
        raise AuthenticationError(
            message="Account temporarily locked due to repeated failed attempts",
            error_code="ACCOUNT_LOCKED",
        )
    if user.status in (UserStatus.BLOCKED, UserStatus.INACTIVE):
        raise AuthenticationError(message="Account is disabled", error_code="ACCOUNT_DISABLED")

    if not verify_password(password, user.password_hash):
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= 5:
            user.locked_until = now + timedelta(minutes=15)
        await db.commit()
        raise AuthenticationError(message="Invalid credentials")

    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = now

    delivery_profile = None
    if expected_role == UserRole.DELIVERY:
        dp_res = await db.execute(
            select(DeliveryProfile).where(DeliveryProfile.user_id == user.id)
        )
        delivery_profile = dp_res.scalar_one_or_none()

    bundle = await _issue_session_tokens(db, user, request, delivery_profile=delivery_profile)
    await record_audit_log(
        db,
        action=f"{expected_role.value}_login",
        resource_type="user",
        user_id=user.id,
        resource_id=user.id,
        request=request,
    )
    return bundle


async def rotate_refresh_token(
    db: AsyncSession, refresh_token: str, request: Request
) -> dict[str, Any]:
    """Rotate refresh token with reuse detection."""
    try:
        payload = decode_refresh_token(refresh_token)
    except ValueError as exc:
        raise AuthenticationError(message="Invalid or expired refresh token") from exc

    sid = try_parse_uuid(payload.get("sid", ""))
    uid = try_parse_uuid(payload.get("sub", ""))
    if not sid or not uid:
        raise AuthenticationError(message="Malformed refresh token")

    token_hash = hash_refresh_token(refresh_token)
    sess_res = await db.execute(select(RefreshSession).where(RefreshSession.id == sid))
    session = sess_res.scalar_one_or_none()
    now = datetime.now(timezone.utc)

    if session is None or session.user_id != uid:
        raise AuthenticationError(message="Session not found")

    if session.revoked_at is not None or session.token_hash != token_hash:
        # Refresh token reuse detected -> revoke all active sessions for user
        await db.execute(
            update(RefreshSession)
            .where(RefreshSession.user_id == uid, RefreshSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await db.commit()
        raise AuthenticationError(message="Refresh token has been revoked")

    if session.expires_at <= now:
        raise AuthenticationError(message="Refresh token expired")

    user_res = await db.execute(
        select(User).where(User.id == uid, User.deleted_at.is_(None))
    )
    user = user_res.scalar_one_or_none()
    if user is None or user.status != UserStatus.ACTIVE:
        raise AuthenticationError(message="User account is not active")

    new_sid = uuid.uuid4()
    access_token, new_refresh_token = create_token_pair(
        user_id=str(user.id),
        role=user.role.value,
        session_id=str(new_sid),
        additional_claims={"email": user.email},
    )
    new_session = RefreshSession(
        id=new_sid,
        user_id=user.id,
        token_hash=hash_refresh_token(new_refresh_token),
        device_info=session.device_info,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("User-Agent"),
        expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        last_used_at=now,
    )
    db.add(new_session)
    await db.flush()

    session.revoked_at = now
    session.replaced_by_session_id = new_sid
    session.last_used_at = now
    await db.flush()

    return {
        "access_token": access_token,
        "refresh_token": new_refresh_token,
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    }


async def logout_session(
    db: AsyncSession, user: User, refresh_token: Optional[str] = None
) -> None:
    """Revoke single refresh token session."""
    if not refresh_token:
        return
    token_hash = hash_refresh_token(refresh_token)
    now = datetime.now(timezone.utc)
    await db.execute(
        update(RefreshSession)
        .where(
            RefreshSession.user_id == user.id,
            RefreshSession.token_hash == token_hash,
            RefreshSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )


async def logout_all_sessions(db: AsyncSession, user: User) -> None:
    """Revoke all active refresh sessions for user."""
    now = datetime.now(timezone.utc)
    await db.execute(
        update(RefreshSession)
        .where(RefreshSession.user_id == user.id, RefreshSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )


async def request_password_reset(
    db: AsyncSession, email: str, role: UserRole, request: Request
) -> None:
    """Issue SHA-256 hashed password reset token for admin or delivery users."""
    if role == UserRole.CUSTOMER:
        raise ValidationError(message="Customers sign in using Email OTP without passwords")

    email_norm = normalize_email(email)
    res = await db.execute(
        select(User).where(
            User.email_normalized == email_norm,
            User.role == role,
            User.deleted_at.is_(None),
        )
    )
    user = res.scalar_one_or_none()
    if user is None:
        return

    raw_token, token_hash = create_password_reset_token(str(user.id))
    now = datetime.now(timezone.utc)
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=token_hash,
            expires_at=now + timedelta(hours=1),
            ip_address=get_client_ip(request),
        )
    )
    await db.flush()
    reset_url = f"{settings.FRONTEND_URL}/reset-password?token={raw_token}"
    await send_email(
        db,
        to_email=user.email,
        to_name=user.name,
        subject="MotoParts Password Reset Request",
        template_name="generic",
        variables={
            "heading": "Reset Your Password",
            "message": "Click the link below to reset your MotoParts staff password. This link expires in 1 hour.",
            "action_url": reset_url,
            "action_label": "Reset Password",
            "reset_token": raw_token,
        },
    )


async def confirm_password_reset(db: AsyncSession, raw_token: str, new_password: str) -> None:
    """Validate reset token, update Argon2id password, and revoke existing sessions."""
    validate_password_strength(new_password)
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    now = datetime.now(timezone.utc)

    res = await db.execute(
        select(PasswordResetToken).where(
            PasswordResetToken.token_hash == token_hash,
            PasswordResetToken.consumed_at.is_(None),
            PasswordResetToken.expires_at > now,
        )
    )
    reset_row = res.scalar_one_or_none()
    if reset_row is None or not verify_password_reset_token(raw_token, reset_row.token_hash):
        raise AuthenticationError(message="Invalid or expired password reset token")

    user_res = await db.execute(select(User).where(User.id == reset_row.user_id))
    user = user_res.scalar_one_or_none()
    if user is None:
        raise NotFoundError(message="User not found")

    user.password_hash = hash_password(new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    reset_row.consumed_at = now
    await logout_all_sessions(db, user)


async def change_staff_password(
    db: AsyncSession, user: User, current_password: str, new_password: str
) -> None:
    """Change password for authenticated admin/delivery user."""
    if user.role == UserRole.CUSTOMER or not user.password_hash:
        raise ValidationError(message="Password change is only supported for password-based accounts")
    if not verify_password(current_password, user.password_hash):
        raise AuthenticationError(message="Current password is incorrect")
    validate_password_strength(new_password)
    user.password_hash = hash_password(new_password)
    await db.flush()
