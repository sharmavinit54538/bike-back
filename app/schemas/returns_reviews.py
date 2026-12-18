"""
Pydantic schemas for returns, refunds, and verified product reviews.
"""
from datetime import date
from typing import Optional

from pydantic import BaseModel, Field

from app.models.enums import ReturnReason


class ReturnItemRequest(BaseModel):
    order_item_id: str
    quantity: int = Field(default=1, ge=1, le=99)
    reason: ReturnReason
    reason_detail: Optional[str] = Field(default=None, max_length=500)


class CreateReturnRequest(BaseModel):
    order_id: str
    items: list[ReturnItemRequest] = Field(min_length=1)
    images: list[str] = Field(default_factory=list)
    preferred_pickup_date: Optional[date] = None


class ApproveReturnRequest(BaseModel):
    notes: Optional[str] = Field(default=None, max_length=500)
    pickup_scheduled_at: Optional[str] = None


class RejectReturnRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=255)
    notes: Optional[str] = Field(default=None, max_length=500)


class SchedulePickupRequest(BaseModel):
    pickup_scheduled_at: Optional[str] = None
    mark_picked_up: bool = False
    restock_eligible: bool = True
    inspection_notes: Optional[str] = Field(default=None, max_length=500)


class ProcessRefundRequest(BaseModel):
    method: str = Field(default="bank_transfer", max_length=50)
    gateway_reference: Optional[str] = Field(default=None, max_length=100)
    notes: Optional[str] = Field(default=None, max_length=500)


class CreateReviewRequest(BaseModel):
    rating: int = Field(ge=1, le=5)
    title: Optional[str] = Field(default=None, max_length=200)
    comment: Optional[str] = Field(default=None, max_length=2000)
    images: list[str] = Field(default_factory=list)


class UpdateReviewRequest(BaseModel):
    rating: Optional[int] = Field(default=None, ge=1, le=5)
    title: Optional[str] = Field(default=None, max_length=200)
    comment: Optional[str] = Field(default=None, max_length=2000)
