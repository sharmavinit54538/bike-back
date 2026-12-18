"""Pydantic schemas for catalog product images."""
from typing import List

from pydantic import BaseModel, Field


class ProductImageItem(BaseModel):
    """Single product image metadata item."""

    filename: str
    storage_path: str
    url: str
    legacy_path: str
    alt_text: str
    display_order: int = Field(ge=0)
    is_primary: bool
    mime_type: str
    size_bytes: int = Field(ge=0)


class ProductImageSet(BaseModel):
    """Ordered image collection for a product SKU."""

    frontend_id: str
    sku: str
    name: str
    primary_image: str
    image_count: int = Field(ge=0)
    images: List[ProductImageItem]
