"""
Integration tests for Health Checks, File Uploads, Storefront Public APIs, Catalog, Garage, Cart & Wishlist.
"""
import io
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cart import Coupon
from app.models.catalog import (
    BikeBrand,
    BikeModel,
    BikeVariant,
    BikeYear,
    Brand,
    Category,
    Product,
    ProductCompatibility,
    ProductImage,
)
from app.models.content_system import Banner, CMSPage
from app.models.enums import BannerPosition, CompatibilityStatus, CouponType
from app.models.inventory import Inventory


async def _seed_catalog_fixture(db: AsyncSession):
    cat = Category(name="Brake Parts", slug="brake-parts")
    brand = Brand(name="Brembo", slug="brembo", is_oem=False)
    bb = BikeBrand(name="KTM", slug="ktm")
    db.add_all([cat, brand, bb])
    await db.flush()

    bm = BikeModel(bike_brand_id=bb.id, name="390 Duke", slug="ktm-duke-390")
    db.add(bm)
    await db.flush()

    by = BikeYear(bike_model_id=bm.id, year=2024)
    db.add(by)
    await db.flush()

    bv = BikeVariant(bike_year_id=by.id, name="Gen 3 LC4c", slug="gen-3-lc4c", cc=399)
    db.add(bv)
    await db.flush()

    prod = Product(
        sku="MP-BRM-001",
        name="Brembo Sintered Brake Pads",
        slug="brembo-sintered-brake-pads",
        short_description="High friction sintered pads",
        brand_id=brand.id,
        category_id=cat.id,
        price=Decimal("2890.00"),
        original_price=Decimal("3400.00"),
        stock_quantity=10,
        is_featured=True,
        is_best_seller=True,
        is_new=True,
        rating=Decimal("4.9"),
        review_count=12,
    )
    db.add(prod)
    await db.flush()
    db.add(ProductImage(product_id=prod.id, url="/images/brake.svg", is_primary=True))
    db.add(
        ProductCompatibility(
            product_id=prod.id,
            bike_brand_id=bb.id,
            bike_model_id=bm.id,
            bike_year_id=by.id,
            bike_variant_id=bv.id,
            compatibility=CompatibilityStatus.CONFIRMED,
        )
    )
    db.add(Inventory(product_id=prod.id, available_quantity=10))
    now = datetime.now(timezone.utc)
    db.add(
        Coupon(
            code="RIDE10",
            description="10% off",
            type=CouponType.PERCENTAGE,
            value=Decimal("10"),
            min_order_amount=Decimal("1499"),
            max_discount_amount=Decimal("500"),
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=30),
            usage_limit=100,
        )
    )
    db.add(
        Banner(
            title="Hero Banner",
            image_url="/images/engine.svg",
            position=BannerPosition.HOME_HERO,
            is_active=True,
        )
    )
    db.add(CMSPage(title="About MotoParts", slug="about", content="Rider parts", is_published=True))
    await db.commit()
    return cat, brand, bb, bm, by, bv, prod


@pytest.mark.asyncio
async def test_health_storefront_and_uploads(client: AsyncClient, db_session: AsyncSession):
    await _seed_catalog_fixture(db_session)

    live = await client.get("/health/live")
    assert live.status_code == 200 and live.json()["status"] == "alive"

    ready = await client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json()["checks"]["database"] == "healthy"

    banners = await client.get("/api/v1/banners")
    assert banners.status_code == 200 and len(banners.json()["data"]) == 1

    offers = await client.get("/api/v1/offers")
    assert offers.status_code == 200 and offers.json()["data"][0]["code"] == "RIDE10"

    page = await client.get("/api/v1/pages/about")
    assert page.status_code == 200 and page.json()["data"]["title"] == "About MotoParts"

    contact = await client.post(
        "/api/v1/contact",
        json={"name": "Rohan", "email": "rohan@example.com", "message": "Need help with fitment"},
    )
    assert contact.status_code == 201

    # Login customer for upload
    otp_r = await client.post("/api/v1/auth/send-otp", json={"email": "uploader@example.com"})
    ver_r = await client.post(
        "/api/v1/auth/verify-otp",
        json={
            "email": "uploader@example.com",
            "otp": otp_r.json()["data"]["dev_otp"],
            "challenge_id": otp_r.json()["data"]["challenge_id"],
        },
    )
    token = ver_r.json()["data"]["access_token"]

    img_buf = io.BytesIO()
    Image.new("RGB", (32, 32), color="red").save(img_buf, format="PNG")
    img_buf.seek(0)
    up_resp = await client.post(
        "/api/v1/uploads/image",
        files={"file": ("pad.png", img_buf, "image/png")},
        data={"folder": "products"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert up_resp.status_code == 200
    assert up_resp.json()["data"]["url"].startswith("/storage/products/")


@pytest.mark.asyncio
async def test_catalog_compatibility_garage_cart_merge_and_wishlist(
    client: AsyncClient, db_session: AsyncSession
):
    cat, brand, bb, bm, by, bv, prod = await _seed_catalog_fixture(db_session)

    # Catalog & search
    p_list = await client.get(f"/api/v1/products?bike_brand_id={bb.slug}&min_price=1000")
    assert p_list.status_code == 200
    assert len(p_list.json()["data"]) == 1

    # Product detail by slug alias, /slug/{slug}, and UUID
    p_detail_id = await client.get(f"/api/v1/products/{prod.id}")
    assert p_detail_id.status_code == 200
    assert p_detail_id.json()["data"]["sku"] == "MP-BRM-001"
    p_detail_slug = await client.get(f"/api/v1/products/slug/{prod.slug}")
    assert p_detail_slug.status_code == 200
    assert p_detail_slug.json()["data"]["slug"] == prod.slug
    p_detail_alt = await client.get(f"/api/v1/products/{prod.slug}")
    assert p_detail_alt.status_code == 200
    assert p_detail_alt.json()["data"]["discount_percentage"] == 15.0

    suggest = await client.get("/api/v1/search/suggestions?q=Brembo")
    assert suggest.status_code == 200 and len(suggest.json()["data"]) >= 1

    compat = await client.get(
        f"/api/v1/compatibility/check?product_id={prod.id}&bike_brand_id={bb.id}&bike_model_id={bm.id}&bike_year=2024&bike_variant_id={bv.id}"
    )
    assert compat.status_code == 200
    assert compat.json()["data"]["compatible"] is True
    assert compat.json()["data"]["status"] == "confirmed"

    # Anonymous cart
    anon_headers = {"X-Session-Id": "anon-sess-001"}
    add_anon = await client.post(
        "/api/v1/cart/items",
        json={"product_id": str(prod.id), "quantity": 1},
        headers=anon_headers,
    )
    assert add_anon.status_code == 201
    assert add_anon.json()["data"]["item_count"] == 1

    # Customer logs in with X-Session-Id -> cart merges automatically
    otp_r = await client.post("/api/v1/auth/send-otp", json={"email": "garager@example.com"})
    ver_r = await client.post(
        "/api/v1/auth/verify-otp",
        json={
            "email": "garager@example.com",
            "otp": otp_r.json()["data"]["dev_otp"],
            "challenge_id": otp_r.json()["data"]["challenge_id"],
        },
        headers=anon_headers,
    )
    token = ver_r.json()["data"]["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    cart_after_login = await client.get("/api/v1/cart", headers=auth_headers)
    assert cart_after_login.status_code == 200
    assert cart_after_login.json()["data"]["item_count"] == 1

    # Apply coupon RIDE10
    cpn_resp = await client.post(
        "/api/v1/cart/coupon", json={"code": "RIDE10"}, headers=auth_headers
    )
    assert cpn_resp.status_code == 200
    assert cpn_resp.json()["data"]["discount"] == 289.0

    # Save for later & move back
    sfl = await client.post(
        f"/api/v1/cart/items/{prod.id}/save-for-later", headers=auth_headers
    )
    assert sfl.status_code == 200 and len(sfl.json()["data"]["saved_for_later"]) == 1
    mtc = await client.post(
        f"/api/v1/cart/saved-for-later/{prod.id}/move-to-cart", headers=auth_headers
    )
    assert mtc.status_code == 200 and mtc.json()["data"]["item_count"] == 1

    # Garage add + compatible parts
    g_add = await client.post(
        "/api/v1/garage",
        json={
            "brand_id": str(bb.id),
            "model_id": str(bm.id),
            "year_id": str(by.id),
            "variant_id": str(bv.id),
            "is_primary": True,
        },
        headers=auth_headers,
    )
    assert g_add.status_code == 201
    g_parts = await client.get("/api/v1/garage/compatible-parts", headers=auth_headers)
    assert g_parts.status_code == 200 and len(g_parts.json()["data"]) == 1

    # Wishlist
    w_add = await client.post(
        "/api/v1/wishlist/items", json={"product_id": str(prod.id)}, headers=auth_headers
    )
    assert w_add.status_code == 201
    w_chk = await client.get(f"/api/v1/wishlist/check/{prod.id}", headers=auth_headers)
    assert w_chk.json()["data"]["is_wishlisted"] is True
