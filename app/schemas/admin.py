"""
Pydantic schemas for Admin CRUD, Operations, Warehouses, Suppliers, CMS, and Settings.
"""
from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from pydantic import BaseModel, EmailStr, Field

from app.models.enums import (
    BannerPosition,
    CompatibilityStatus,
    CouponType,
    InventoryTransactionType,
    OrderStatus,
    UserStatus,
)


class AdminProductCreate(BaseModel):
    sku: str = Field(min_length=2, max_length=50)
    name: str = Field(min_length=2, max_length=255)
    slug: Optional[str] = Field(default=None, max_length=255)
    short_description: Optional[str] = None
    description: Optional[str] = None
    brand_id: str
    category_id: str
    subcategory_id: Optional[str] = None
    is_oem: bool = False
    is_genuine_oem: bool = False
    is_universal_fit: bool = False
    oem_part_number: Optional[str] = None
    manufacturer_part_number: Optional[str] = None
    barcode: Optional[str] = None
    hsn_code: Optional[str] = None
    tax_rate: Decimal = Decimal("18.00")
    price: Decimal = Field(ge=0)
    original_price: Decimal = Field(ge=0)
    cost_price: Optional[Decimal] = Field(default=None, ge=0)
    stock_quantity: int = Field(default=0, ge=0)
    min_stock_level: int = Field(default=5, ge=0)
    warranty_months: int = Field(default=0, ge=0)
    return_eligible: bool = True
    return_window_days: int = Field(default=10, ge=0)
    is_active: bool = True
    is_featured: bool = False
    is_best_seller: bool = False
    is_new: bool = False
    tags: list[str] = Field(default_factory=list)
    images: list[str] = Field(default_factory=list)
    specifications: dict[str, str] = Field(default_factory=dict)


class AdminProductUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=255)
    short_description: Optional[str] = None
    description: Optional[str] = None
    brand_id: Optional[str] = None
    category_id: Optional[str] = None
    subcategory_id: Optional[str] = None
    is_oem: Optional[bool] = None
    is_genuine_oem: Optional[bool] = None
    is_universal_fit: Optional[bool] = None
    oem_part_number: Optional[str] = None
    price: Optional[Decimal] = Field(default=None, ge=0)
    original_price: Optional[Decimal] = Field(default=None, ge=0)
    cost_price: Optional[Decimal] = Field(default=None, ge=0)
    stock_quantity: Optional[int] = Field(default=None, ge=0)
    min_stock_level: Optional[int] = Field(default=None, ge=0)
    warranty_months: Optional[int] = Field(default=None, ge=0)
    is_active: Optional[bool] = None
    is_featured: Optional[bool] = None
    is_best_seller: Optional[bool] = None
    is_new: Optional[bool] = None
    tags: Optional[list[str]] = None
    images: Optional[list[str]] = None
    specifications: Optional[dict[str, str]] = None


class AdminCategoryCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    slug: Optional[str] = Field(default=None, max_length=100)
    description: Optional[str] = None
    image_url: Optional[str] = None
    icon: Optional[str] = None
    parent_id: Optional[str] = None
    display_order: int = 0
    is_active: bool = True


class AdminCategoryUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    description: Optional[str] = None
    image_url: Optional[str] = None
    icon: Optional[str] = None
    parent_id: Optional[str] = None
    display_order: Optional[int] = None
    is_active: Optional[bool] = None


class AdminBrandCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    slug: Optional[str] = Field(default=None, max_length=100)
    logo_url: Optional[str] = None
    description: Optional[str] = None
    is_oem: bool = False
    website_url: Optional[str] = None
    country_of_origin: Optional[str] = None
    display_order: int = 0
    is_active: bool = True


class AdminBrandUpdate(BaseModel):
    name: Optional[str] = None
    logo_url: Optional[str] = None
    description: Optional[str] = None
    is_oem: Optional[bool] = None
    website_url: Optional[str] = None
    country_of_origin: Optional[str] = None
    display_order: Optional[int] = None
    is_active: Optional[bool] = None


class AdminBikeBrandCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    slug: Optional[str] = None
    logo_url: Optional[str] = None
    description: Optional[str] = None
    country_of_origin: Optional[str] = None
    is_active: bool = True


class AdminBikeModelCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    slug: Optional[str] = None
    image_url: Optional[str] = None
    description: Optional[str] = None
    launch_year: Optional[int] = None
    is_active: bool = True


class AdminBikeYearCreate(BaseModel):
    year: int = Field(ge=1950, le=2100)
    is_active: bool = True


class AdminBikeVariantCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    slug: Optional[str] = None
    engine: Optional[str] = None
    cc: Optional[int] = Field(default=None, ge=50, le=3000)
    fuel_type: Optional[str] = "petrol"
    transmission: Optional[str] = None
    is_active: bool = True


class AdminCompatibilityCreate(BaseModel):
    product_id: str
    bike_brand_id: str
    bike_model_id: str
    bike_year_id: str
    bike_variant_id: Optional[str] = None
    year_from: Optional[int] = None
    year_to: Optional[int] = None
    compatibility: CompatibilityStatus = CompatibilityStatus.CONFIRMED
    notes: Optional[str] = None


class AdminCompatibilityBulkCreate(BaseModel):
    items: list[AdminCompatibilityCreate] = Field(min_length=1)


class InventoryAdjustRequest(BaseModel):
    quantity_change: int
    type: InventoryTransactionType = InventoryTransactionType.ADJUSTMENT
    notes: Optional[str] = Field(default=None, max_length=500)


class AdminOrderStatusUpdate(BaseModel):
    status: OrderStatus
    notes: Optional[str] = None
    tracking_number: Optional[str] = None
    courier_name: Optional[str] = None
    cancellation_reason: Optional[str] = None


class AssignDeliveryRequest(BaseModel):
    delivery_user_id: str
    pickup_warehouse_id: Optional[str] = None
    notes: Optional[str] = None


class AdminCustomerStatusUpdate(BaseModel):
    status: UserStatus


class AdminDeliveryPersonCreate(BaseModel):
    email: EmailStr
    name: str = Field(min_length=2, max_length=100)
    password: str = Field(min_length=8, max_length=128)
    employee_id: str = Field(min_length=2, max_length=20)
    phone: str = Field(min_length=10, max_length=20)
    vehicle_type: Optional[str] = "motorcycle"
    vehicle_number: Optional[str] = None
    license_number: Optional[str] = None
    aadhaar_number: Optional[str] = None
    pan_number: Optional[str] = None
    bank_account_number: Optional[str] = None
    bank_ifsc: Optional[str] = None
    bank_account_holder: Optional[str] = None


class AdminDeliveryPersonUpdate(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    vehicle_type: Optional[str] = None
    vehicle_number: Optional[str] = None
    is_available: Optional[bool] = None


class AdminCouponCreate(BaseModel):
    code: str = Field(min_length=2, max_length=50)
    description: Optional[str] = None
    type: CouponType
    value: Decimal = Field(gt=0)
    min_order_amount: Decimal = Field(default=Decimal("0.00"), ge=0)
    max_discount_amount: Optional[Decimal] = Field(default=None, ge=0)
    valid_from: datetime
    valid_until: datetime
    usage_limit: Optional[int] = Field(default=None, ge=1)
    per_user_limit: int = Field(default=1, ge=1)
    is_active: bool = True
    new_users_only: bool = False


class AdminCouponUpdate(BaseModel):
    description: Optional[str] = None
    value: Optional[Decimal] = Field(default=None, gt=0)
    min_order_amount: Optional[Decimal] = Field(default=None, ge=0)
    max_discount_amount: Optional[Decimal] = Field(default=None, ge=0)
    valid_until: Optional[datetime] = None
    usage_limit: Optional[int] = Field(default=None, ge=1)
    is_active: Optional[bool] = None


class AdminBannerCreate(BaseModel):
    title: Optional[str] = None
    subtitle: Optional[str] = None
    image_url: str = Field(min_length=1, max_length=500)
    mobile_image_url: Optional[str] = None
    link_url: Optional[str] = None
    link_text: Optional[str] = None
    position: BannerPosition = BannerPosition.HOME_HERO
    display_order: int = 0
    is_active: bool = True
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None


class AdminBannerUpdate(BaseModel):
    title: Optional[str] = None
    subtitle: Optional[str] = None
    image_url: Optional[str] = None
    link_url: Optional[str] = None
    link_text: Optional[str] = None
    position: Optional[BannerPosition] = None
    display_order: Optional[int] = None
    is_active: Optional[bool] = None


class AdminShippingZoneCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    description: Optional[str] = None
    states: list[str] = Field(default_factory=list)
    cities: list[str] = Field(default_factory=list)
    pincodes: list[str] = Field(default_factory=list)
    base_shipping_cost: Decimal = Decimal("99.00")
    free_shipping_threshold: Decimal = Decimal("1999.00")
    express_shipping_cost: Decimal = Decimal("149.00")
    estimated_days_min: int = 3
    estimated_days_max: int = 5
    cod_available: bool = True
    is_active: bool = True
    priority: int = 0


class AdminPostcodeCreate(BaseModel):
    pincode: str = Field(pattern=r"^\d{6}$")
    city: str = Field(min_length=2, max_length=100)
    state: str = Field(min_length=2, max_length=100)
    shipping_zone_id: Optional[str] = None
    is_serviceable: bool = True
    delivery_days_min: int = 2
    delivery_days_max: int = 5
    cod_available: bool = True


class AdminWarehouseCreate(BaseModel):
    code: str = Field(min_length=2, max_length=20)
    name: str = Field(min_length=2, max_length=100)
    address_line_1: str = Field(min_length=3, max_length=255)
    city: str
    state: str
    pincode: str = Field(pattern=r"^\d{6}$")
    manager_name: Optional[str] = None
    manager_phone: Optional[str] = None
    manager_email: Optional[EmailStr] = None
    capacity_sqft: Optional[int] = None
    capacity_percent: int = Field(default=0, ge=0, le=100)
    total_skus: int = Field(default=0, ge=0)
    is_active: bool = True
    is_default: bool = False


class AdminSupplierCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    code: Optional[str] = None
    contact_person: Optional[str] = None
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    lead_time_days: int = Field(default=7, ge=1)
    categories: list[str] = Field(default_factory=list)
    rating: Decimal = Field(default=Decimal("5.00"), ge=0, le=5)
    is_active: bool = True


class AdminCMSPageCreate(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    slug: str = Field(min_length=1, max_length=120)
    content: str = ""
    excerpt: Optional[str] = None
    meta_title: Optional[str] = None
    meta_description: Optional[str] = None
    is_published: bool = True


class AdminSettingsUpdate(BaseModel):
    settings: dict[str, Any]


class ContactInquiryCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: Optional[str] = Field(default=None, max_length=20)
    subject: str = Field(default="General Inquiry", max_length=200)
    message: str = Field(min_length=5, max_length=4000)
