"""
End-to-End lifecycle tests covering Checkout, Idempotency, Stock Locking,
Delivery OTP + COD, GST PDF Invoice, Verified Review, Return + Refund, and Admin Analytics.
"""
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.cart import Coupon
from app.models.catalog import Brand, Category, Product
from app.models.content_system import Notification, ServiceablePostcode, ShippingZone
from app.models.enums import CouponType, UserRole, UserStatus
from app.models.inventory import Inventory
from app.models.user import DeliveryProfile, User


@pytest.mark.asyncio
async def test_complete_order_delivery_review_and_return_e2e(
    client: AsyncClient, db_session: AsyncSession
):
    # Setup admin, delivery, catalog, inventory, coupon, shipping zone
    admin = User(
        email="admin@motoparts.com",
        password_hash=hash_password("Admin@1234"),
        role=UserRole.ADMIN,
        status=UserStatus.ACTIVE,
        email_verified=True,
        name="Admin",
    )
    del_u = User(
        email="driver@motoparts.com",
        password_hash=hash_password("Driver@1234"),
        role=UserRole.DELIVERY,
        status=UserStatus.ACTIVE,
        email_verified=True,
        name="Driver One",
        phone="+91 98765 00001",
    )
    cat = Category(name="Engine Parts", slug="engine-parts")
    brand = Brand(name="Motul", slug="motul")
    db_session.add_all([admin, del_u, cat, brand])
    await db_session.flush()

    db_session.add(
        DeliveryProfile(user_id=del_u.id, employee_id="DEL-01", phone="+91 98765 00001")
    )
    prod = Product(
        sku="MP-MOT-002",
        name="Motul 7100 4T Engine Oil",
        slug="motul-7100-4t",
        brand_id=brand.id,
        category_id=cat.id,
        price=Decimal("1500.00"),
        original_price=Decimal("1700.00"),
        stock_quantity=5,
        return_eligible=True,
        return_window_days=10,
    )
    db_session.add(prod)
    await db_session.flush()
    db_session.add(Inventory(product_id=prod.id, available_quantity=5, reorder_point=2))

    zone = ShippingZone(
        name="BLR Zone",
        base_shipping_cost=Decimal("99.00"),
        free_shipping_threshold=Decimal("1999.00"),
        express_shipping_cost=Decimal("149.00"),
    )
    db_session.add(zone)
    await db_session.flush()
    db_session.add(
        ServiceablePostcode(
            pincode="560038",
            city="Bengaluru",
            state="Karnataka",
            shipping_zone_id=zone.id,
            is_serviceable=True,
            cod_available=True,
        )
    )
    now = datetime.now(timezone.utc)
    db_session.add(
        Coupon(
            code="RIDE10",
            description="10% off",
            type=CouponType.PERCENTAGE,
            value=Decimal("10"),
            min_order_amount=Decimal("1000"),
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=10),
        )
    )
    await db_session.commit()

    # 1. Customer OTP Login
    otp_r = await client.post("/api/v1/auth/send-otp", json={"email": "buyer@example.com"})
    ver_r = await client.post(
        "/api/v1/auth/verify-otp",
        json={
            "email": "buyer@example.com",
            "otp": otp_r.json()["data"]["dev_otp"],
            "challenge_id": otp_r.json()["data"]["challenge_id"],
        },
    )
    cust_headers = {"Authorization": f"Bearer {ver_r.json()['data']['access_token']}"}

    # 2. Create Address & Validate Serviceability
    addr_resp = await client.post(
        "/api/v1/customers/me/addresses",
        json={
            "type": "home",
            "name": "Buyer Rider",
            "phone": "+91 98100 12345",
            "address_line_1": "42 Indiranagar",
            "city": "Bengaluru",
            "state": "Karnataka",
            "pincode": "560038",
            "is_default": True,
        },
        headers=cust_headers,
    )
    assert addr_resp.status_code == 201
    addr_id = addr_resp.json()["data"]["id"]

    # 3. Add 2 units to cart (2 * 1500 = 3000) & verify oversell rejected
    oversell = await client.post(
        "/api/v1/cart/items",
        json={"product_id": str(prod.id), "quantity": 99},
        headers=cust_headers,
    )
    assert oversell.status_code == 409

    add_cart = await client.post(
        "/api/v1/cart/items",
        json={"product_id": str(prod.id), "quantity": 2},
        headers=cust_headers,
    )
    assert add_cart.status_code == 201

    # 4. Validate & Calculate Checkout
    chk_val = await client.post(
        "/api/v1/checkout/validate",
        json={
            "address_id": addr_id,
            "coupon_code": "RIDE10",
            "delivery_method": "standard",
            "payment_method": "cod",
        },
        headers=cust_headers,
    )
    assert chk_val.status_code == 200
    assert chk_val.json()["data"]["inventory_reserved"] is True

    calc = await client.post(
        "/api/v1/checkout/calculate",
        json={"address_id": addr_id, "coupon_code": "RIDE10", "delivery_method": "standard"},
        headers=cust_headers,
    )
    assert calc.status_code == 200
    # 3000 subtotal - 300 discount = 2700 + 486 GST + 0 free shipping = 3186
    assert calc.json()["data"]["total"] == 3186.0

    # 5. Place Order with Idempotency-Key (replaying same key returns same order)
    order_payload = {
        "address_id": addr_id,
        "coupon_code": "RIDE10",
        "delivery_method": "standard",
        "payment_method": "cod",
    }
    ord_resp = await client.post(
        "/api/v1/orders",
        json=order_payload,
        headers={**cust_headers, "Idempotency-Key": "idem-e2e-001"},
    )
    assert ord_resp.status_code == 201
    order_id = ord_resp.json()["data"]["id"]

    replay_resp = await client.post(
        "/api/v1/orders",
        json=order_payload,
        headers={**cust_headers, "Idempotency-Key": "idem-e2e-001"},
    )
    assert replay_resp.status_code == 201
    assert replay_resp.json()["data"]["id"] == order_id

    conflict_resp = await client.post(
        "/api/v1/orders",
        json={**order_payload, "delivery_method": "express"},
        headers={**cust_headers, "Idempotency-Key": "idem-e2e-001"},
    )
    assert conflict_resp.status_code == 409

    # Download GST Invoice PDF
    inv_pdf = await client.get(f"/api/v1/orders/{order_id}/invoice", headers=cust_headers)
    assert inv_pdf.status_code == 200
    assert inv_pdf.headers["content-type"] == "application/pdf"
    assert inv_pdf.content.startswith(b"%PDF")

    # 6. Admin processes order & assigns to delivery partner
    adm_login = await client.post(
        "/api/v1/auth/admin/login",
        json={"email": "admin@motoparts.com", "password": "Admin@1234"},
    )
    adm_headers = {"Authorization": f"Bearer {adm_login.json()['data']['access_token']}"}

    for st in ("processing", "packed", "ready_for_pickup"):
        st_resp = await client.patch(
            f"/api/v1/admin/orders/{order_id}/status",
            json={"status": st},
            headers=adm_headers,
        )
        assert st_resp.status_code == 200

    assign = await client.post(
        f"/api/v1/admin/orders/{order_id}/assign-delivery",
        json={"delivery_user_id": str(del_u.id)},
        headers=adm_headers,
    )
    assert assign.status_code == 200

    # 7. Delivery partner picks up, goes out for delivery, and completes with OTP + COD
    del_login = await client.post(
        "/api/v1/auth/delivery/login",
        json={"email": "driver@motoparts.com", "password": "Driver@1234"},
    )
    del_headers = {"Authorization": f"Bearer {del_login.json()['data']['access_token']}"}

    assert (
        await client.post(
            f"/api/v1/delivery/orders/{order_id}/pickup", json={}, headers=del_headers
        )
    ).status_code == 200

    ofd = await client.post(
        f"/api/v1/delivery/orders/{order_id}/out-for-delivery", headers=del_headers
    )
    assert ofd.status_code == 200
    assert "otp" not in ofd.json()["data"]  # Delivery partner cannot read OTP via API

    # Customer reads delivery OTP from their notification
    notifs = (await client.get("/api/v1/notifications", headers=cust_headers)).json()["data"]
    otp_match = re.search(r"Delivery OTP:\s*(\d{6})", notifs[0]["message"])
    assert otp_match is not None
    del_otp = otp_match.group(1)

    delivered = await client.post(
        f"/api/v1/delivery/orders/{order_id}/deliver",
        json={"otp": del_otp, "cod_collected": True, "collected_amount": 3186.0},
        headers=del_headers,
    )
    assert delivered.status_code == 200
    assert delivered.json()["data"]["order_status"] == "delivered"
    assert delivered.json()["data"]["payment_status"] == "paid"

    # 8. Customer submits verified purchase review & admin approves
    rev = await client.post(
        f"/api/v1/products/{prod.id}/reviews",
        json={"rating": 5, "title": "Genuine oil", "comment": "Smooth shifting!"},
        headers=cust_headers,
    )
    assert rev.status_code == 201
    rev_id = rev.json()["data"]["id"]
    assert (
        await client.patch(f"/api/v1/admin/reviews/{rev_id}/approve", headers=adm_headers)
    ).status_code == 200

    # 9. Customer requests return -> Admin approves -> Admin processes refund -> Stock restored
    order_detail = (await client.get(f"/api/v1/orders/{order_id}", headers=cust_headers)).json()["data"]
    oi_id = order_detail["items"][0]["id"]

    ret = await client.post(
        "/api/v1/returns",
        json={
            "order_id": order_id,
            "items": [{"order_item_id": oi_id, "quantity": 1, "reason": "defective"}],
        },
        headers=cust_headers,
    )
    assert ret.status_code == 201
    ret_id = ret.json()["data"]["id"]

    assert (
        await client.post(
            f"/api/v1/admin/returns/{ret_id}/approve", json={"notes": "Approved"}, headers=adm_headers
        )
    ).status_code == 200

    refund = await client.post(
        f"/api/v1/admin/refunds/{ret_id}/process",
        json={"method": "bank_transfer"},
        headers=adm_headers,
    )
    assert refund.status_code == 200
    assert refund.json()["data"]["status"] == "completed"

    # Duplicate refund blocked
    dup_refund = await client.post(
        f"/api/v1/admin/refunds/{ret_id}/process",
        json={"method": "bank_transfer"},
        headers=adm_headers,
    )
    assert dup_refund.status_code == 409

    # Verify inventory restored (5 initial - 2 ordered + 1 returned = 4)
    inv_row = (
        await db_session.execute(select(Inventory).where(Inventory.product_id == prod.id))
    ).scalar_one()
    await db_session.refresh(inv_row)
    assert inv_row.available_quantity == 4

    # 10. Admin Dashboard, Roles (strictly 3), and Audit Logs
    dash = await client.get("/api/v1/admin/dashboard", headers=adm_headers)
    assert dash.status_code == 200 and dash.json()["data"]["kpis"]["total_orders"] == 1

    roles = await client.get("/api/v1/admin/roles", headers=adm_headers)
    assert roles.status_code == 200
    assert [r["role"] for r in roles.json()["data"]] == ["customer", "admin", "delivery"]

    audits = await client.get("/api/v1/admin/audit-logs", headers=adm_headers)
    assert audits.status_code == 200 and len(audits.json()["data"]) >= 1
