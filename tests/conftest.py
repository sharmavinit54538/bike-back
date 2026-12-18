"""Shared test fixtures for unit, integration, and e2e tests."""
import io
import os
from collections.abc import AsyncGenerator, Iterator
from pathlib import Path

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from PIL import Image
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("APP_DEBUG", "true")
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")
os.environ.setdefault("SMTP_ENABLED", "false")

from app.core.config import Settings, settings
from app.database.redis import cache_delete_pattern, close_redis
from app.database.session import get_db
from app.main import app, create_app
from app.models import Base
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
    local_app = create_app(
        settings=cfg,
        storage_service=storage,
        product_image_service=image_service,
    )
    with TestClient(local_app) as tc:
        yield tc


@pytest_asyncio.fixture(scope="function")
async def test_engine():
    engine = create_async_engine(settings.TEST_DATABASE_URL, poolclass=NullPool, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        table_names = [t.name for t in reversed(Base.metadata.sorted_tables)]
        if table_names:
            await conn.execute(
                text("TRUNCATE TABLE " + ", ".join(table_names) + " RESTART IDENTITY CASCADE")
            )
    await cache_delete_pattern("*")
    yield engine
    await close_redis()
    await engine.dispose()


@pytest_asyncio.fixture(scope="function")
async def db_session(test_engine) -> AsyncGenerator[AsyncSession, None]:
    session_factory = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
        autocommit=False,
    )
    async with session_factory() as session:
        yield session
        await session.rollback()


@pytest_asyncio.fixture(scope="function")
async def client(test_engine) -> AsyncGenerator[AsyncClient, None]:
    session_factory = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
        autocommit=False,
    )

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise
            finally:
                await session.close()

    app.dependency_overrides[get_db] = _override_get_db
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as ac:
        yield ac
    app.dependency_overrides.clear()
