"""
Pydantic schemas for shopping cart, wishlist, and coupon operations.
"""
from typing import Optional

from pydantic import BaseModel, Field


class AddToCartRequest(BaseModel):
    product_id: str
    quantity: int = Field(default=1, ge=1, le=99)
    selected_variant: Optional[str] = Field(default=None, max_length=100)


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(ge=0, le=99)


class ApplyCouponRequest(BaseModel):
    code: str = Field(min_length=2, max_length=50)


class WishlistAddRequest(BaseModel):
    product_id: str
