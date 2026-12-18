"""FastAPI application entrypoint, middleware, static storage mounts, and health checks."""
from __future__ import annotations

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse, ORJSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.exceptions import (
    AppException,
    ValidationError,
    app_exception_handler,
    validation_exception_handler,
)
from app.core.logging import get_logger, setup_logging
from app.database.redis import check_redis_health, close_redis
from app.database.session import check_db_health, close_db
from app.dependencies.services import get_product_image_service, get_storage_service
from app.middleware.security import RequestContextAndSecurityMiddleware
from app.services.product_image_service import DEFAULT_SEED_IMAGES_DIR, ProductImageService
from app.services.storage_service import StorageService

logger = get_logger(__name__)


async def _collect_health_checks(storage: StorageService) -> tuple[bool, dict[str, str]]:
    """Run readiness checks for database, Redis, and configured file storage."""
    db_ok = await check_db_health()
    redis_ok = await check_redis_health()
    storage_ok = storage.check_health()
    all_ok = db_ok and redis_ok and storage_ok
    checks = {
        "database": "healthy" if db_ok else "unavailable",
        "redis": "healthy" if redis_ok else "unavailable",
        "storage": "healthy" if storage_ok else "unavailable",
    }
    return all_ok, checks


async def _handle_app_exception(request: Request, exc: Exception) -> Response:
    """Adapt AppException handler to Starlette's Exception handler signature."""
    assert isinstance(exc, AppException)
    return await app_exception_handler(request, exc)


async def _handle_validation_exception(request: Request, exc: Exception) -> Response:
    """Adapt ValidationError handler to Starlette's Exception handler signature."""
    assert isinstance(exc, ValidationError)
    return await validation_exception_handler(request, exc)


def create_app(
    *,
    settings: Optional[Settings] = None,
    storage_service: Optional[StorageService] = None,
    product_image_service: Optional[ProductImageService] = None,
) -> FastAPI:
    """Create and configure the MotoParts FastAPI application."""
    cfg = settings or get_settings()
    storage = storage_service or StorageService()
    image_service = product_image_service or ProductImageService(settings=cfg)
    started_at = time.monotonic()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        setup_logging()
        Path(cfg.LOCAL_STORAGE_PATH).mkdir(parents=True, exist_ok=True)
        if image_service.backend == "local" and DEFAULT_SEED_IMAGES_DIR.is_dir():
            result = image_service.sync_seed_product_images(DEFAULT_SEED_IMAGES_DIR)
            logger.info("product_images_synced", **result)
        yield
        await close_redis()
        await close_db()

    app = FastAPI(
        title=cfg.APP_NAME,
        version="1.0.0",
        description="Production-ready MotoParts E-Commerce Backend API (Customer, Admin & Delivery).",
        debug=cfg.APP_DEBUG,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        default_response_class=ORJSONResponse,
        lifespan=lifespan,
    )

    app.add_middleware(RequestContextAndSecurityMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    if cfg.ALLOWED_HOSTS and "*" not in cfg.ALLOWED_HOSTS:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=cfg.ALLOWED_HOSTS)

    app.add_exception_handler(AppException, _handle_app_exception)
    app.add_exception_handler(ValidationError, _handle_validation_exception)

    @app.exception_handler(RequestValidationError)
    async def request_validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "unknown")
        errors = []
        for err in exc.errors():
            loc = ".".join(str(part) for part in err.get("loc", []) if part != "body")
            errors.append(
                {
                    "field": loc or None,
                    "message": err.get("msg", "Invalid input"),
                    "code": str(err.get("type", "VALIDATION_ERROR")).upper(),
                }
            )
        return JSONResponse(
            status_code=422,
            content={
                "success": False,
                "message": "Validation failed",
                "error_code": "VALIDATION_ERROR",
                "errors": errors,
                "details": {},
                "request_id": request_id,
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "unknown")
        logger.exception("unhandled_exception", request_id=request_id, error=str(exc))
        return JSONResponse(
            status_code=500,
            content={
                "success": False,
                "message": "An unexpected error occurred",
                "error_code": "INTERNAL_ERROR",
                "errors": [],
                "details": {"detail": str(exc)} if cfg.is_development else {},
                "request_id": request_id,
            },
        )

    app.dependency_overrides[get_storage_service] = lambda: storage
    app.dependency_overrides[get_product_image_service] = lambda: image_service

    if image_service.backend == "local":
        local_root = Path(cfg.LOCAL_STORAGE_PATH)
        local_root.mkdir(parents=True, exist_ok=True)
        products_dir = local_root / "products"
        products_dir.mkdir(parents=True, exist_ok=True)
        storage_url_prefix = "/" + cfg.LOCAL_STORAGE_URL.strip("/")
        app.mount(
            storage_url_prefix,
            StaticFiles(directory=str(local_root)),
            name="storage",
        )
        # Also expose /images/products to match legacy frontend manifest paths directly.
        app.mount(
            "/images/products",
            StaticFiles(directory=str(products_dir)),
            name="product_images_legacy",
        )

    @app.get("/", tags=["Health"])
    async def root() -> dict[str, object]:
        return {
            "name": cfg.APP_NAME,
            "version": "1.0.0",
            "environment": cfg.APP_ENV,
            "status": "running",
            "docs_url": "/docs",
            "redoc_url": "/redoc",
            "openapi_url": "/openapi.json",
            "health_url": "/health",
            "api_prefix": cfg.API_PREFIX,
        }

    @app.get("/health/live", tags=["Health"])
    async def health_live() -> dict[str, str]:
        return {"status": "alive"}

    @app.get("/health/ready", tags=["Health"])
    async def health_ready() -> JSONResponse:
        all_ready, checks = await _collect_health_checks(storage)
        payload = {
            "status": "ready" if all_ready else "not_ready",
            "checks": checks,
        }
        code = status.HTTP_200_OK if all_ready else status.HTTP_503_SERVICE_UNAVAILABLE
        return JSONResponse(status_code=code, content=payload)

    @app.get("/health", tags=["Health"])
    async def health_full() -> dict[str, object]:
        all_ok, checks = await _collect_health_checks(storage)
        return {
            "status": "healthy" if all_ok else "degraded",
            "version": "1.0.0",
            "environment": cfg.APP_ENV,
            "uptime_seconds": int(time.monotonic() - started_at),
            "checks": checks,
        }

    app.include_router(api_router, prefix=cfg.API_PREFIX)
    return app


app = create_app()
