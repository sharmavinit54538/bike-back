"""Shared test fixtures for unit and integration tests."""
import io
from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.core.config import Settings
from app.main import create_app
from app.services.product_image_service import ProductImageService
from app.services.storage_service import StorageService


def make_image_bytes(fmt: str = "WEBP", size: tuple[int, int] = (32, 32)) -> bytes:
    """Create valid in-memory image bytes via Pillow."""
    buf = io.BytesIO()
    img = Image.new("RGB", size, color=(24, 90, 160))
    img.save(buf, format=fmt)
    return buf.getvalue()


@pytest.fixture
def tmp_storage(tmp_path: Path) -> StorageService:
    """Provide an isolated local StorageService backed by tmp_path."""
    storage = StorageService()
    storage.backend = "local"
    storage.local_root = tmp_path / "storage"
    storage.local_root.mkdir(parents=True, exist_ok=True)
    return storage


@pytest.fixture
def tmp_image_service(tmp_path: Path) -> ProductImageService:
    """Provide ProductImageService wired to an isolated temporary storage directory."""
    return ProductImageService(
        backend="local",
        local_root=tmp_path / "storage",
        local_url_prefix="/storage",
    )


@pytest.fixture
def test_client(tmp_path: Path) -> Iterator[TestClient]:
    """Provide a FastAPI TestClient using an isolated temporary storage root."""
    storage_root = tmp_path / "storage"
    cfg = Settings(
        APP_ENV="development",
        LOCAL_STORAGE_PATH=str(storage_root),
        LOCAL_STORAGE_URL="/storage",
    )
    storage = StorageService()
    storage.backend = "local"
    storage.local_root = storage_root
    storage.local_root.mkdir(parents=True, exist_ok=True)

    image_service = ProductImageService(settings=cfg)
    app = create_app(
        settings=cfg,
        storage_service=storage,
        product_image_service=image_service,
    )
    with TestClient(app) as client:
        yield client
