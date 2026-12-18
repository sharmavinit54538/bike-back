"""
Request context, security headers, body size guard, and structured access logging middleware.
"""
import time
import uuid

import structlog
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger("http")

MAX_JSON_BODY_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_UPLOAD_BODY_BYTES = 15 * 1024 * 1024  # 15 MB


class RequestContextAndSecurityMiddleware(BaseHTTPMiddleware):
    """Attach request IDs, enforce body limits, add security headers, and log requests."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        request_id = request.headers.get("X-Request-ID") or f"req_{uuid.uuid4().hex[:12]}"
        request.state.request_id = request_id

        content_length = request.headers.get("content-length")
        if content_length:
            try:
                size = int(content_length)
                is_upload = "/uploads" in request.url.path or "/proof" in request.url.path
                limit = MAX_UPLOAD_BODY_BYTES if is_upload else MAX_JSON_BODY_BYTES
                if size > limit:
                    return JSONResponse(
                        status_code=413,
                        content={
                            "success": False,
                            "message": "Request payload too large",
                            "error_code": "PAYLOAD_TOO_LARGE",
                            "errors": [],
                            "details": {"max_bytes": limit},
                            "request_id": request_id,
                        },
                    )
            except ValueError:
                pass

        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(
            request_id=request_id,
            method=request.method,
            path=request.url.path,
        )

        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000, 2)

        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=()"
        if settings.is_production:
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains"
            )
            response.headers["Content-Security-Policy"] = "default-src 'self'"

        logger.info(
            "http_request",
            status_code=response.status_code,
            duration_ms=duration_ms,
        )
        return response
