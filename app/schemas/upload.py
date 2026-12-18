"""Pydantic schemas for file uploads and standardized API responses."""
from typing import Generic, Optional, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PaginationMeta(BaseModel):
    """Pagination metadata matching API specification."""

    page: int = Field(ge=1)
    limit: int = Field(ge=1)
    total: int = Field(ge=0)
    total_pages: int = Field(ge=0)


class ApiResponse(BaseModel, Generic[T]):
    """Standard API success envelope."""

    success: bool = True
    message: str
    data: T
    meta: Optional[PaginationMeta] = None
    request_id: Optional[str] = None


class UploadedFileData(BaseModel):
    """Metadata returned after uploading an image or document."""

    url: str
    path: str
    size: int = Field(ge=0)
    mime_type: str
    width: Optional[int] = Field(default=None, ge=1)
    height: Optional[int] = Field(default=None, ge=1)
