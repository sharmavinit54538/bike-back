"""Dependency providers for upload and catalog image services."""
from functools import lru_cache

from app.services.product_image_service import ProductImageService
from app.services.storage_service import StorageService, storage_service


def get_storage_service() -> StorageService:
    """Return configured StorageService instance."""
    return storage_service


@lru_cache
def get_product_image_service() -> ProductImageService:
    """Return singleton ProductImageService using configured storage settings."""
    return ProductImageService()
