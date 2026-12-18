"""
Pydantic schemas for motorcycle hierarchy and customer garage.
"""
from datetime import date
from typing import Optional

from pydantic import BaseModel, Field


class GarageBikeCreate(BaseModel):
    brand_id: str
    model_id: str
    year_id: str
    variant_id: str
    is_primary: bool = False
    nickname: Optional[str] = Field(default=None, max_length=100)
    registration_number: Optional[str] = Field(default=None, max_length=20)
    purchase_date: Optional[date] = None
