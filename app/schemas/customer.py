"""
Pydantic schemas for customer profile, addresses, and serviceability validation.
"""
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field

from app.models.enums import AddressType


class CustomerProfileUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    phone: Optional[str] = Field(default=None, min_length=10, max_length=20)
    avatar_url: Optional[str] = Field(default=None, max_length=500)


class AddressCreate(BaseModel):
    type: AddressType = AddressType.HOME
    name: str = Field(min_length=2, max_length=100)
    phone: str = Field(min_length=10, max_length=20)
    address_line_1: str = Field(min_length=3, max_length=255)
    address_line_2: Optional[str] = Field(default=None, max_length=255)
    landmark: Optional[str] = Field(default=None, max_length=100)
    city: str = Field(min_length=2, max_length=100)
    district: Optional[str] = Field(default=None, max_length=100)
    state: str = Field(min_length=2, max_length=100)
    country: str = Field(default="India", max_length=100)
    pincode: str = Field(pattern=r"^\d{6}$")
    latitude: Optional[Decimal] = None
    longitude: Optional[Decimal] = None
    is_default: bool = False
    delivery_instructions: Optional[str] = None


class AddressUpdate(BaseModel):
    type: Optional[AddressType] = None
    name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    phone: Optional[str] = Field(default=None, min_length=10, max_length=20)
    address_line_1: Optional[str] = Field(default=None, min_length=3, max_length=255)
    address_line_2: Optional[str] = Field(default=None, max_length=255)
    landmark: Optional[str] = Field(default=None, max_length=100)
    city: Optional[str] = Field(default=None, min_length=2, max_length=100)
    district: Optional[str] = Field(default=None, max_length=100)
    state: Optional[str] = Field(default=None, min_length=2, max_length=100)
    country: Optional[str] = Field(default=None, max_length=100)
    pincode: Optional[str] = Field(default=None, pattern=r"^\d{6}$")
    latitude: Optional[Decimal] = None
    longitude: Optional[Decimal] = None
    is_default: Optional[bool] = None
    delivery_instructions: Optional[str] = None


class ServiceabilityCheckRequest(BaseModel):
    pincode: str = Field(pattern=r"^\d{6}$")
