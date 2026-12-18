"""
Pydantic schemas for delivery partner operations.
"""
from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, Field

from app.models.enums import DeliveryFailureReason


class ConfirmPickupRequest(BaseModel):
    picked_up_at: Optional[datetime] = None
    warehouse_id: Optional[str] = None
    notes: Optional[str] = Field(default=None, max_length=500)


class CompleteDeliveryRequest(BaseModel):
    otp: str = Field(min_length=4, max_length=10, pattern=r"^\d+$")
    delivered_at: Optional[datetime] = None
    proof_images: list[str] = Field(default_factory=list)
    customer_signature: Optional[str] = None
    cod_collected: bool = False
    collected_amount: Optional[float] = Field(default=None, ge=0)
    notes: Optional[str] = Field(default=None, max_length=500)


class FailedDeliveryRequest(BaseModel):
    reason: DeliveryFailureReason
    reason_detail: Optional[str] = Field(default=None, max_length=1000)
    attempted_at: Optional[datetime] = None
    reschedule_requested: bool = False
    preferred_date: Optional[date] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
