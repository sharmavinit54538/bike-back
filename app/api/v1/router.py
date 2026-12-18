"""
API v1 main router aggregating all domain endpoint routers.
"""
from fastapi import APIRouter

from app.api.v1.endpoints import (
    admin_catalog,
    admin_ops,
    auth,
    bikes,
    cart,
    catalog,
    customers,
    delivery,
    garage,
    notifications,
    orders,
    payments,
    product_images,
    returns,
    reviews,
    storefront,
    uploads,
    wishlist,
)

api_router = APIRouter()

# Keep static /products/images routes registered before dynamic /products/{product_id} routes.
api_router.include_router(product_images.router)
api_router.include_router(auth.router)
api_router.include_router(customers.router)
api_router.include_router(bikes.router)
api_router.include_router(garage.router)
api_router.include_router(catalog.router)
api_router.include_router(cart.router)
api_router.include_router(wishlist.router)
api_router.include_router(orders.router)
api_router.include_router(payments.router)
api_router.include_router(delivery.router)
api_router.include_router(returns.router)
api_router.include_router(reviews.router)
api_router.include_router(notifications.router)
api_router.include_router(storefront.router)
api_router.include_router(uploads.router)
api_router.include_router(admin_catalog.router)
api_router.include_router(admin_ops.router)
