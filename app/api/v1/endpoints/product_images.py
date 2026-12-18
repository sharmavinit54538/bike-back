"""Catalog product image endpoints."""
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Request

from app.core.constants import DEFAULT_LIMIT, DEFAULT_PAGE, MAX_LIMIT
from app.dependencies.services import get_product_image_service
from app.schemas.product_image import ProductImageSet
from app.schemas.upload import ApiResponse, PaginationMeta
from app.services.product_image_service import ProductImageService

router = APIRouter(prefix="/products/images", tags=["Product Images"])


@router.get("", response_model=ApiResponse[List[ProductImageSet]])
async def list_product_images(
    request: Request,
    search: Optional[str] = Query(default=None, description="Filter by SKU, product ID, or part name"),
    page: int = Query(default=DEFAULT_PAGE, ge=1),
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    image_service: ProductImageService = Depends(get_product_image_service),
) -> ApiResponse[List[ProductImageSet]]:
    """List catalog product image collections with pagination and search."""
    items, total, total_pages = image_service.list_products(
        search=search,
        page=page,
        limit=limit,
    )
    return ApiResponse[List[ProductImageSet]](
        message="Product images retrieved",
        data=[ProductImageSet(**item) for item in items],
        meta=PaginationMeta(
            page=page,
            limit=limit,
            total=total,
            total_pages=total_pages,
        ),
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/{identifier}", response_model=ApiResponse[ProductImageSet])
async def get_product_images(
    request: Request,
    identifier: str,
    image_service: ProductImageService = Depends(get_product_image_service),
) -> ApiResponse[ProductImageSet]:
    """Retrieve ordered product images for a SKU (e.g. MP-BRM-001) or product ID (e.g. prod-01)."""
    item = image_service.get_product(identifier)
    return ApiResponse[ProductImageSet](
        message="Product images retrieved",
        data=ProductImageSet(**item),
        request_id=getattr(request.state, "request_id", None),
    )
