"""
Unit tests for security primitives, pricing calculations, and order state machine.
"""
from decimal import Decimal

import pytest

from app.core.exceptions import InvalidStatusTransitionError
from app.core.security import (
    create_token_pair,
    decode_access_token,
    decode_refresh_token,
    decrypt_pii,
    encrypt_pii,
    hash_password,
    otp_manager,
    verify_password,
)
from app.models.enums import OrderStatus
from app.services.cart_service import compute_shipping_and_totals
from app.services.order_service import assert_order_transition


def test_argon2_password_hashing():
    hashed = hash_password("StrongPass@2026")
    assert hashed != "StrongPass@2026"
    assert verify_password("StrongPass@2026", hashed) is True
    assert verify_password("WrongPass@2026", hashed) is False


def test_pii_aes_gcm_roundtrip():
    aadhaar = "1234-5678-9012"
    enc = encrypt_pii(aadhaar)
    assert enc and enc != aadhaar
    assert decrypt_pii(enc) == aadhaar


def test_jwt_rs256_access_and_refresh_types():
    access, refresh = create_token_pair("user-123", "customer", "sess-456")
    acc_payload = decode_access_token(access)
    assert acc_payload["sub"] == "user-123"
    assert acc_payload["role"] == "customer"

    ref_payload = decode_refresh_token(refresh)
    assert ref_payload["sid"] == "sess-456"

    with pytest.raises(ValueError):
        decode_access_token(refresh)


def test_otp_hashing_bound_to_challenge():
    otp = otp_manager.generate_otp()
    assert len(otp) == 6 and otp.isdigit()
    h = otp_manager.hash_otp(otp, "chlg-1")
    assert otp_manager.verify_otp(otp, "chlg-1", h) is True
    assert otp_manager.verify_otp(otp, "chlg-2", h) is False
    assert otp_manager.verify_otp("000000" if otp != "000000" else "111111", "chlg-1", h) is False


def test_cart_pricing_and_gst_calculations():
    # Below 1999 -> standard shipping 99
    low = compute_shipping_and_totals(subtotal=Decimal("1000"), discount=Decimal("100"))
    assert low["shipping"] == Decimal("99.00")
    assert low["tax"] == Decimal("162.00")  # 18% of 900
    assert low["total"] == Decimal("1161.00")

    # Above or equal 1999 -> free standard shipping
    free = compute_shipping_and_totals(subtotal=Decimal("2000"), discount=Decimal("200"))
    assert free["shipping"] == Decimal("0.00")
    assert free["tax"] == Decimal("324.00")  # 18% of 1800
    assert free["total"] == Decimal("2124.00")

    # Express shipping
    exp = compute_shipping_and_totals(
        subtotal=Decimal("2500"), discount=Decimal("0"), delivery_method="express"
    )
    assert exp["shipping"] == Decimal("149.00")

    # Empty cart
    empty = compute_shipping_and_totals(subtotal=Decimal("0"), discount=Decimal("0"))
    assert empty["total"] == Decimal("0.00")


def test_order_state_machine_transitions():
    assert_order_transition(OrderStatus.CONFIRMED, OrderStatus.PROCESSING)
    assert_order_transition(OrderStatus.OUT_FOR_DELIVERY, OrderStatus.DELIVERED)
    with pytest.raises(InvalidStatusTransitionError):
        assert_order_transition(OrderStatus.DELIVERED, OrderStatus.CANCELLED)
    with pytest.raises(InvalidStatusTransitionError):
        assert_order_transition(OrderStatus.CANCELLED, OrderStatus.CONFIRMED)
