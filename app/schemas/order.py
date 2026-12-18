"""
Pydantic schemas for checkout, orders, cancellation, and COD payments.
"""
from typing import Optional

from pydantic import BaseModel, Field

from app.models.enums import PaymentMethod


class CheckoutValidateRequest(BaseModel):
    address_id: str
    coupon_code: Optional[str] = Field(default=None, max_length=50)
    delivery_method: str = Field(default="standard", pattern="^(standard|express)$")
    payment_method: PaymentMethod = PaymentMethod.COD


class CheckoutCalculateRequest(BaseModel):
    address_id: Optional[str] = None
    coupon_code: Optional[str] = Field(default=None, max_length=50)
    delivery_method: str = Field(default="standard", pattern="^(standard|express)$")
    payment_method: PaymentMethod = PaymentMethod.COD


class CreateOrderRequest(BaseModel):
    address_id: str
    billing_address_id: Optional[str] = None
    coupon_code: Optional[str] = Field(default=None, max_length=50)
    delivery_method: str = Field(default="standard", pattern="^(standard|express)$")
    payment_method: PaymentMethod = PaymentMethod.COD
    notes: Optional[str] = Field(default=None, max_length=1000)


class CancelOrderRequest(BaseModel):
    reason: str = Field(min_length=2, max_length=100)
    reason_detail: Optional[str] = Field(default=None, max_length=1000)


class CODInitiateRequest(BaseModel):
    order_id: str


class CODConfirmRequest(BaseModel):
    collected_amount: float = Field(gt=0)
    notes: Optional[str] = Field(default=None, max_length=500)
