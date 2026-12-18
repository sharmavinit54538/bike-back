"""
Integration tests for Customer OTP Auth, Staff Logins, JWT Rotation, RBAC, and Password Reset.
"""
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.enums import UserRole, UserStatus
from app.models.user import DeliveryProfile, PasswordResetToken, User


@pytest.mark.asyncio
async def test_customer_otp_flow_and_auto_registration(client: AsyncClient):
    # 1. Send OTP
    resp = await client.post("/api/v1/auth/send-otp", json={"email": "newrider@example.com"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    challenge_id = body["data"]["challenge_id"]
    otp = body["data"]["dev_otp"]

    # 2. Wrong OTP fails with remaining attempts
    bad = await client.post(
        "/api/v1/auth/verify-otp",
        json={"email": "newrider@example.com", "otp": "000000" if otp != "000000" else "999999", "challenge_id": challenge_id},
    )
    assert bad.status_code == 400
    assert bad.json()["error_code"] == "OTP_INVALID"
    assert bad.json()["details"]["attempts_remaining"] == 4

    # 3. Resend cooldown active immediately
    cool = await client.post(
        "/api/v1/auth/resend-otp",
        json={"email": "newrider@example.com", "challenge_id": challenge_id},
    )
    assert cool.status_code == 429
    assert cool.json()["error_code"] == "OTP_RESEND_COOLDOWN"

    # 4. Valid OTP creates user and returns tokens
    ok = await client.post(
        "/api/v1/auth/verify-otp",
        json={"email": "newrider@example.com", "otp": otp, "challenge_id": challenge_id},
    )
    assert ok.status_code == 200
    data = ok.json()["data"]
    assert data["is_new_customer"] is True
    assert data["user"]["role"] == "customer"
    access = data["access_token"]
    refresh = data["refresh_token"]

    # 5. Replay of consumed OTP fails
    replay = await client.post(
        "/api/v1/auth/verify-otp",
        json={"email": "newrider@example.com", "otp": otp, "challenge_id": challenge_id},
    )
    assert replay.status_code == 400

    # 6. Access /auth/me and /auth/sessions
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
    assert me.status_code == 200
    assert me.json()["data"]["email"] == "newrider@example.com"

    # 7. Customer blocked from /admin/*
    forbidden = await client.get(
        "/api/v1/admin/dashboard", headers={"Authorization": f"Bearer {access}"}
    )
    assert forbidden.status_code == 403

    # 8. Refresh token rotation & reuse detection
    ref_resp = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert ref_resp.status_code == 200
    new_refresh = ref_resp.json()["data"]["refresh_token"]
    assert new_refresh != refresh

    # Reusing rotated old refresh token revokes session chain
    reuse_resp = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert reuse_resp.status_code == 401
    after_reuse = await client.post("/api/v1/auth/refresh", json={"refresh_token": new_refresh})
    assert after_reuse.status_code == 401


@pytest.mark.asyncio
async def test_admin_and_delivery_login_and_password_reset(
    client: AsyncClient, db_session: AsyncSession
):
    admin = User(
        email="admin@motoparts.com",
        password_hash=hash_password("Admin@1234"),
        role=UserRole.ADMIN,
        status=UserStatus.ACTIVE,
        email_verified=True,
        name="Admin Test",
    )
    del_u = User(
        email="del@motoparts.com",
        password_hash=hash_password("Delivery@1234"),
        role=UserRole.DELIVERY,
        status=UserStatus.ACTIVE,
        email_verified=True,
        name="Delivery Test",
    )
    db_session.add_all([admin, del_u])
    await db_session.flush()
    db_session.add(
        DeliveryProfile(user_id=del_u.id, employee_id="DEL99", phone="+91 99999 88888")
    )
    await db_session.commit()

    # Admin login
    adm_resp = await client.post(
        "/api/v1/auth/admin/login",
        json={"email": "admin@motoparts.com", "password": "Admin@1234"},
    )
    assert adm_resp.status_code == 200
    assert adm_resp.json()["data"]["user"]["role"] == "admin"
    assert len(adm_resp.json()["data"]["user"]["permissions"]) > 10

    # Delivery login includes delivery_profile
    del_resp = await client.post(
        "/api/v1/auth/delivery/login",
        json={"email": "del@motoparts.com", "password": "Delivery@1234"},
    )
    assert del_resp.status_code == 200
    assert del_resp.json()["data"]["user"]["delivery_profile"]["employee_id"] == "DEL99"

    # Change password
    del_token = del_resp.json()["data"]["access_token"]
    chg = await client.patch(
        "/api/v1/auth/change-password",
        json={
            "current_password": "Delivery@1234",
            "new_password": "NewDelivery@1234",
            "confirm_password": "NewDelivery@1234",
        },
        headers={"Authorization": f"Bearer {del_token}"},
    )
    assert chg.status_code == 200

    # Login with new password works
    del_resp2 = await client.post(
        "/api/v1/auth/delivery/login",
        json={"email": "del@motoparts.com", "password": "NewDelivery@1234"},
    )
    assert del_resp2.status_code == 200

    # Forgot password non-enumerating
    fp = await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "nonexistent@motoparts.com", "role": "admin"},
    )
    assert fp.status_code == 200

    res_rows = (await db_session.execute(select(PasswordResetToken))).scalars().all()
    assert len(res_rows) == 0
