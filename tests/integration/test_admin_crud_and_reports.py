"""
Integration tests for Admin Catalog CRUD, Bike Hierarchy, Inventory, Operations,
Warehouses, Suppliers, CMS, Settings, and Analytics Reports.
"""
from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.enums import UserRole, UserStatus
from app.models.user import User


@pytest.mark.asyncio
async def test_admin_catalog_operations_and_reports(
    client: AsyncClient, db_session: AsyncSession
):
    admin = User(
        email="superadmin@motoparts.com",
        password_hash=hash_password("SuperAdmin@123"),
        role=UserRole.ADMIN,
        status=UserStatus.ACTIVE,
        email_verified=True,
        name="Super Admin",
    )
    db_session.add(admin)
    await db_session.commit()

    login = await client.post(
        "/api/v1/auth/admin/login",
        json={"email": "superadmin@motoparts.com", "password": "SuperAdmin@123"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}

    # 1. Category & Brand CRUD
    cat_r = await client.post(
        "/api/v1/admin/categories",
        json={"name": "Brake Parts", "description": "Pads & discs"},
        headers=headers,
    )
    assert cat_r.status_code == 201
    cat_id = cat_r.json()["data"]["id"]

    brand_r = await client.post(
        "/api/v1/admin/brands",
        json={"name": "Brembo", "is_oem": False},
        headers=headers,
    )
    assert brand_r.status_code == 201
    brand_id = brand_r.json()["data"]["id"]

    # 2. Bike Hierarchy CRUD
    bb_id = (
        await client.post("/api/v1/admin/bike-brands", json={"name": "KTM"}, headers=headers)
    ).json()["data"]["id"]
    bm_id = (
        await client.post(
            f"/api/v1/admin/bike-brands/{bb_id}/models",
            json={"name": "390 Duke"},
            headers=headers,
        )
    ).json()["data"]["id"]
    by_id = (
        await client.post(
            f"/api/v1/admin/bike-models/{bm_id}/years",
            json={"year": 2024},
            headers=headers,
        )
    ).json()["data"]["id"]
    bv_id = (
        await client.post(
            f"/api/v1/admin/bike-years/{by_id}/variants",
            json={"name": "Gen 3 LC4c", "engine": "398.6cc", "cc": 399},
            headers=headers,
        )
    ).json()["data"]["id"]

    # 3. Product CRUD + Compatibility + Inventory Adjust + CSV Export
    prod_r = await client.post(
        "/api/v1/admin/products",
        json={
            "sku": "MP-BRM-999",
            "name": "Brembo Racing Pad",
            "brand_id": brand_id,
            "category_id": cat_id,
            "price": 3200,
            "original_price": 3600,
            "stock_quantity": 12,
            "images": ["/images/brake.svg"],
            "specifications": {"Compound": "Sintered"},
        },
        headers=headers,
    )
    assert prod_r.status_code == 201
    prod_id = prod_r.json()["data"]["id"]

    comp_r = await client.post(
        "/api/v1/admin/compatibility",
        json={
            "product_id": prod_id,
            "bike_brand_id": bb_id,
            "bike_model_id": bm_id,
            "bike_year_id": by_id,
            "bike_variant_id": bv_id,
            "compatibility": "confirmed",
        },
        headers=headers,
    )
    assert comp_r.status_code == 201

    inv_adj = await client.patch(
        f"/api/v1/admin/inventory/{prod_id}/adjust",
        json={"quantity_change": 5, "type": "purchase", "notes": "Restock batch"},
        headers=headers,
    )
    assert inv_adj.status_code == 200
    assert inv_adj.json()["data"]["available_quantity"] == 17

    inv_hist = await client.get(f"/api/v1/admin/inventory/history/{prod_id}", headers=headers)
    assert inv_hist.status_code == 200 and len(inv_hist.json()["data"]) == 1

    csv_exp = await client.get("/api/v1/admin/products/export", headers=headers)
    assert csv_exp.status_code == 200 and "MP-BRM-999" in csv_exp.text

    # 4. Delivery Personnel, Warehouses, Suppliers, Coupons, Banners, Shipping, CMS, Settings
    dp_r = await client.post(
        "/api/v1/admin/delivery-personnel",
        json={
            "email": "rider2@motoparts.com",
            "name": "Rider Two",
            "password": "RiderTwo@123",
            "employee_id": "DEL002",
            "phone": "+91 98765 11111",
            "aadhaar_number": "9999-8888-7777",
        },
        headers=headers,
    )
    assert dp_r.status_code == 201
    dp_id = dp_r.json()["data"]["id"]
    assert (
        await client.get(f"/api/v1/admin/delivery-personnel/{dp_id}/performance", headers=headers)
    ).status_code == 200

    assert (
        await client.post(
            "/api/v1/admin/warehouses",
            json={
                "code": "BLR-01",
                "name": "Bengaluru Hub",
                "address_line_1": "Whitefield",
                "city": "Bengaluru",
                "state": "Karnataka",
                "pincode": "560066",
            },
            headers=headers,
        )
    ).status_code == 201

    assert (
        await client.post(
            "/api/v1/admin/suppliers",
            json={"name": "Brembo India", "city": "Pune", "lead_time_days": 3},
            headers=headers,
        )
    ).status_code == 201

    now = datetime.now(timezone.utc)
    assert (
        await client.post(
            "/api/v1/admin/coupons",
            json={
                "code": "NEW20",
                "type": "percentage",
                "value": 20,
                "min_order_amount": 1000,
                "valid_from": now.isoformat(),
                "valid_until": (now + timedelta(days=30)).isoformat(),
            },
            headers=headers,
        )
    ).status_code == 201

    assert (
        await client.post(
            "/api/v1/admin/banners",
            json={"title": "Hero", "image_url": "/images/engine.svg"},
            headers=headers,
        )
    ).status_code == 201

    assert (
        await client.post(
            "/api/v1/admin/shipping-zones",
            json={"name": "South India", "states": ["Karnataka"]},
            headers=headers,
        )
    ).status_code == 201

    assert (
        await client.post(
            "/api/v1/admin/serviceable-postcodes",
            json={"pincode": "560066", "city": "Bengaluru", "state": "Karnataka"},
            headers=headers,
        )
    ).status_code == 201

    assert (
        await client.post(
            "/api/v1/admin/content",
            json={"title": "Warranty Policy", "slug": "warranty", "content": "12 months"},
            headers=headers,
        )
    ).status_code == 201

    assert (
        await client.patch(
            "/api/v1/admin/settings",
            json={"settings": {"general": {"store_name": "MOTOPARTS Pro"}}},
            headers=headers,
        )
    ).status_code == 200

    # 5. All 7 Admin Reports
    for report_path in [
        "sales",
        "orders",
        "products",
        "customers",
        "inventory",
        "delivery-performance",
        "financial",
    ]:
        rep = await client.get(f"/api/v1/admin/reports/{report_path}", headers=headers)
        assert rep.status_code == 200, f"Report {report_path} failed"
