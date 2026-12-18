"""Root v1 API router aggregating endpoint modules."""
from fastapi import APIRouter

from app.api.v1.endpoints import product_images, uploads

api_router = APIRouter()
# Keep static /products/images routes registered before dynamic /products/{product_id} routes.
api_router.include_router(product_images.router)
api_router.include_router(uploads.router)
