"""Unit tests for product image assets, storage service, and DB seeding."""
import io
import uuid
from pathlib import Path

import pytest
from fastapi import UploadFile
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from starlette.datastructures import Headers

from app.core.constants import ALLOWED_IMAGE_TYPES
from app.core.exceptions import NotFoundError, ValidationError
from app.services.product_image_service import (
    DEFAULT_MANIFEST_PATH,
    DEFAULT_SEED_IMAGES_DIR,
    ProductImageService,
)
from app.services.storage_service import StorageService
from scripts.seed_product_images import verify_seed_assets
from tests.conftest import make_image_bytes


@pytest.mark.unit
def test_all_290_seed_and_storage_images_exist_and_verify() -> None:
    """Verify every SKU and all 290 WebP images exist in seed_data and runtime storage."""
    product_count, image_count = verify_seed_assets(
        DEFAULT_MANIFEST_PATH,
        DEFAULT_SEED_IMAGES_DIR,
    )
    assert product_count == 58
    assert image_count == 290

    image_service = ProductImageService()
    items, total, _ = image_service.list_products(page=1, limit=100)
    assert total == 58
    for item in items:
        assert item["image_count"] == 5
        for img in item["images"]:
            assert image_service.exists(img["storage_path"]), f"Missing {img['storage_path']}"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_storage_save_upload_and_validation(tmp_storage: StorageService) -> None:
    """Validate upload persistence, MIME checks, and folder validation."""
    webp_bytes = make_image_bytes("WEBP", (64, 48))
    upload = UploadFile(
        file=io.BytesIO(webp_bytes),
        filename="front-view.webp",
        headers=Headers({"content-type": "image/webp"}),
    )
    stored = await tmp_storage.save_upload(
        upload,
        folder="products",
        allowed_types=ALLOWED_IMAGE_TYPES,
        validate_image=True,
    )
    assert stored["mime_type"] == "image/webp"
    assert str(stored["path"]).startswith("products/")
    assert (tmp_storage.local_root / str(stored["path"])).is_file()

    bad_upload = UploadFile(
        file=io.BytesIO(b"not-an-image"),
        filename="bad.webp",
        headers=Headers({"content-type": "image/webp"}),
    )
    with pytest.raises(ValidationError):
        await tmp_storage.save_upload(
            bad_upload,
            folder="products",
            allowed_types=ALLOWED_IMAGE_TYPES,
            validate_image=True,
        )

    bad_folder = UploadFile(
        file=io.BytesIO(webp_bytes),
        filename="front-view.webp",
        headers=Headers({"content-type": "image/webp"}),
    )
    with pytest.raises(ValidationError):
        await tmp_storage.save_upload(
            bad_folder,
            folder="../escape",
            allowed_types=ALLOWED_IMAGE_TYPES,
            validate_image=True,
        )


@pytest.mark.unit
def test_s3_and_traversal_path_validation(tmp_image_service: ProductImageService) -> None:
    """Validate path traversal rejection and S3 URL construction."""
    with pytest.raises(ValidationError):
        tmp_image_service.get_url("products/../../etc/passwd")

    s3_cdn = ProductImageService(
        backend="s3",
        s3_bucket_name="motoparts-media",
        s3_region="ap-south-1",
        s3_public_url="https://cdn.motoparts.example",
    )
    assert (
        s3_cdn.get_url("products/MP-BRM-001/01.webp")
        == "https://cdn.motoparts.example/products/MP-BRM-001/01.webp"
    )

    s3_default = ProductImageService(
        backend="s3",
        s3_bucket_name="motoparts-media",
        s3_region="ap-south-1",
        s3_public_url="",
        s3_endpoint_url="",
    )
    assert (
        s3_default.get_url("products/MP-BRM-001/01.webp")
        == "https://motoparts-media.s3.ap-south-1.amazonaws.com/products/MP-BRM-001/01.webp"
    )


@pytest.mark.unit
def test_sync_seed_product_images_is_idempotent(tmp_image_service: ProductImageService) -> None:
    """First sync copies all 290 images; second sync skips unchanged files."""
    first = tmp_image_service.sync_seed_product_images(DEFAULT_SEED_IMAGES_DIR)
    assert first == {"total": 290, "synced": 290, "skipped": 0}

    second = tmp_image_service.sync_seed_product_images(DEFAULT_SEED_IMAGES_DIR)
    assert second == {"total": 290, "synced": 0, "skipped": 290}


@pytest.mark.unit
def test_product_image_lookup_and_search(tmp_image_service: ProductImageService) -> None:
    """Lookup works by SKU and frontend ID case-insensitively."""
    by_sku = tmp_image_service.get_product("mp-brm-001")
    by_id = tmp_image_service.get_product("prod-01")
    assert by_sku == by_id
    assert by_sku["image_count"] == 5
    assert by_sku["primary_image"] == "/storage/products/MP-BRM-001/01.webp"
    assert by_sku["images"][0]["is_primary"] is True
    assert all(not img["is_primary"] for img in by_sku["images"][1:])

    eng = tmp_image_service.get_product("prod-eng-01")
    assert eng["sku"] == "MP-KTM-101"

    results, total, total_pages = tmp_image_service.list_products(search="MP-RE--015", page=1, limit=10)
    assert total == 1
    assert total_pages == 1
    assert results[0]["sku"] == "MP-RE--015"

    with pytest.raises(NotFoundError):
        tmp_image_service.get_product("NO-SUCH-SKU")


@pytest.mark.unit
@pytest.mark.asyncio
async def test_seed_database_product_images_sqlite(
    tmp_path: Path,
    tmp_image_service: ProductImageService,
) -> None:
    """Verify database seeding inserts 5 ordered rows per SKU without duplicates."""
    db_path = tmp_path / "test_seed.sqlite"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")

    async with engine.begin() as conn:
        await conn.execute(
            text(
                """
                CREATE TABLE products (
                    id TEXT PRIMARY KEY,
                    sku TEXT NOT NULL,
                    deleted_at TEXT NULL
                )
                """
            )
        )
        await conn.execute(
            text(
                """
                CREATE TABLE product_images (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    alt_text TEXT,
                    display_order INTEGER NOT NULL DEFAULT 0,
                    is_primary BOOLEAN NOT NULL DEFAULT 0
                )
                """
            )
        )
        await conn.execute(
            text("INSERT INTO products (id, sku) VALUES (:id1, :sku1), (:id2, :sku2)"),
            {
                "id1": str(uuid.uuid4()),
                "sku1": "MP-BRM-001",
                "id2": str(uuid.uuid4()),
                "sku2": "MP-KTM-101",
            },
        )

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        first = await tmp_image_service.seed_database(session)
        await session.commit()
        assert first == {"matched_products": 2, "inserted_images": 10, "skipped_images": 0}

        second = await tmp_image_service.seed_database(session)
        await session.commit()
        assert second == {"matched_products": 2, "inserted_images": 0, "skipped_images": 10}

        replaced = await tmp_image_service.seed_database(session, replace_existing=True)
        await session.commit()
        assert replaced == {"matched_products": 2, "inserted_images": 10, "skipped_images": 0}

    await engine.dispose()
