"""
Standardized API response envelopes and pagination schemas.
"""
import math
from typing import Any, Generic, Optional, TypeVar

from fastapi import Request
from pydantic import BaseModel, Field

T = TypeVar("T")


class PaginationMeta(BaseModel):
    """Pagination metadata returned in list responses."""

    page: int
    limit: int
    total: int
    total_pages: int


class APIResponse(BaseModel, Generic[T]):
    """Standard success API envelope."""

    success: bool = True
    message: str = "Operation completed successfully"
    data: Optional[T] = None
    meta: Optional[PaginationMeta] = None
    request_id: str = "unknown"


class ErrorItem(BaseModel):
    """Field-level validation error entry."""

    field: Optional[str] = None
    message: str
    code: str = "VALIDATION_ERROR"


class ErrorResponse(BaseModel):
    """Standard error API envelope."""

    success: bool = False
    message: str
    error_code: str
    errors: list[ErrorItem] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)
    request_id: str = "unknown"


def build_pagination_meta(page: int, limit: int, total: int) -> PaginationMeta:
    """Build normalized pagination metadata."""
    total_pages = max(1, math.ceil(total / limit)) if limit > 0 else 1
    return PaginationMeta(page=page, limit=limit, total=total, total_pages=total_pages)


def get_request_id(request: Optional[Request]) -> str:
    """Extract request_id from request state safely."""
    if request is None:
        return "unknown"
    return getattr(request.state, "request_id", "unknown")


def ok_response(
    data: Any = None,
    message: str = "Operation completed successfully",
    meta: Optional[PaginationMeta] = None,
    request: Optional[Request] = None,
) -> dict[str, Any]:
    """Construct a standard JSON-serializable response payload."""
    payload: dict[str, Any] = {
        "success": True,
        "message": message,
        "data": data,
        "request_id": get_request_id(request),
    }
    if meta is not None:
        payload["meta"] = meta.model_dump()
    return payload
