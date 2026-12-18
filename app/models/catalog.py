"""
Catalog, motorcycle hierarchy, customer garage, and product compatibility models.
"""
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import (
    Base,
    SoftDeleteMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    pg_enum,
)
from app.models.enums import CompatibilityStatus


class Category(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """Hierarchical spare part categories."""

    __tablename__ = "categories"

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    image_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    icon: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    parent_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    meta_title: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    meta_description: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    meta_keywords: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    parent: Mapped[Optional["Category"]] = relationship(
        remote_side="Category.id",
        back_populates="subcategories",
    )
    subcategories: Mapped[list["Category"]] = relationship(back_populates="parent")

    __table_args__ = (
        Index(
            "uq_categories_slug",
            "slug",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "idx_categories_parent",
            "parent_id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "idx_categories_active",
            "is_active",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )


class Brand(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """Spare part manufacturers (OEM and Aftermarket)."""

    __tablename__ = "brands"

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), nullable=False)
    logo_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_oem: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    website_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    country_of_origin: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    meta_title: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    meta_description: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    __table_args__ = (
        Index(
            "uq_brands_slug",
            "slug",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "uq_brands_name",
            "name",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "idx_brands_active",
            "is_active",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )


class BikeBrand(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """Motorcycle manufacturer (e.g., Royal Enfield, KTM, Bajaj)."""

    __tablename__ = "bike_brands"

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), nullable=False)
    logo_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    country_of_origin: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    models: Mapped[list["BikeModel"]] = relationship(
        back_populates="brand",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index(
            "uq_bike_brands_slug",
            "slug",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "uq_bike_brands_name",
            "name",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )


class BikeModel(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """Motorcycle model under a bike brand (e.g., Classic 350, 390 Duke)."""

    __tablename__ = "bike_models"

    bike_brand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("bike_brands.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), nullable=False)
    image_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    launch_year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    brand: Mapped["BikeBrand"] = relationship(back_populates="models")
    years: Mapped[list["BikeYear"]] = relationship(
        back_populates="model",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index(
            "uq_bike_models_brand_slug",
            "bike_brand_id",
            "slug",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "idx_bike_models_brand",
            "bike_brand_id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )


class BikeYear(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """Manufacturing year for a motorcycle model."""

    __tablename__ = "bike_years"

    bike_model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("bike_models.id", ondelete="CASCADE"),
        nullable=False,
    )
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    model: Mapped["BikeModel"] = relationship(back_populates="years")
    variants: Mapped[list["BikeVariant"]] = relationship(
        back_populates="bike_year",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index(
            "uq_bike_years_model_year",
            "bike_model_id",
            "year",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "idx_bike_years_model",
            "bike_model_id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )


class BikeVariant(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """Specific engine/trim variant for a motorcycle year."""

    __tablename__ = "bike_variants"

    bike_year_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("bike_years.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), nullable=False)
    engine: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    cc: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    fuel_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    transmission: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    image_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    bike_year: Mapped["BikeYear"] = relationship(back_populates="variants")

    __table_args__ = (
        Index(
            "uq_bike_variants_year_slug",
            "bike_year_id",
            "slug",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "idx_bike_variants_year",
            "bike_year_id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )


class CustomerBike(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """Saved motorcycle in a customer's garage."""

    __tablename__ = "customer_bikes"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    bike_brand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("bike_brands.id", ondelete="RESTRICT"),
        nullable=False,
    )
    bike_model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("bike_models.id", ondelete="RESTRICT"),
        nullable=False,
    )
    bike_year_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("bike_years.id", ondelete="RESTRICT"),
        nullable=False,
    )
    bike_variant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("bike_variants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    nickname: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    purchase_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    registration_number: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    chassis_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    engine_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    insurance_expiry: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    pollution_cert_expiry: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    last_service_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    last_service_km: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    bike_brand: Mapped["BikeBrand"] = relationship()
    bike_model: Mapped["BikeModel"] = relationship()
    bike_year: Mapped["BikeYear"] = relationship()
    bike_variant: Mapped["BikeVariant"] = relationship()

    __table_args__ = (
        Index(
            "idx_customer_bikes_user",
            "user_id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "uq_customer_bikes_user_primary",
            "user_id",
            unique=True,
            postgresql_where=text("deleted_at IS NULL AND is_primary = TRUE"),
        ),
    )


class Product(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """Motorcycle spare parts product catalog entity."""

    __tablename__ = "products"

    sku: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(255), nullable=False)
    short_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    brand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("brands.id", ondelete="RESTRICT"),
        nullable=False,
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("categories.id", ondelete="RESTRICT"),
        nullable=False,
    )
    subcategory_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_oem: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    oem_part_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    manufacturer_part_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    barcode: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    hsn_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    tax_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("18.00")
    )
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    original_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    cost_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    discount_percentage: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        Computed(
            "CASE WHEN original_price > 0 THEN ROUND(((original_price - price) / original_price) * 100, 2) ELSE 0 END",
            persisted=True,
        ),
        nullable=False,
    )
    stock_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    min_stock_level: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    weight_grams: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    dimensions: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    warranty_months: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    return_eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    return_window_days: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    is_genuine_oem: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_universal_fit: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_featured: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_best_seller: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_new: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    meta_title: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    meta_description: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    meta_keywords: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    tags: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text), nullable=True)
    rating: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), nullable=False, default=Decimal("0.00")
    )
    review_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    view_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    purchase_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    brand: Mapped["Brand"] = relationship(foreign_keys=[brand_id])
    category: Mapped["Category"] = relationship(foreign_keys=[category_id])
    subcategory: Mapped[Optional["Category"]] = relationship(foreign_keys=[subcategory_id])
    images: Mapped[list["ProductImage"]] = relationship(
        back_populates="product",
        order_by="ProductImage.display_order",
        cascade="all, delete-orphan",
    )
    specifications: Mapped[list["ProductSpecification"]] = relationship(
        back_populates="product",
        order_by="ProductSpecification.display_order",
        cascade="all, delete-orphan",
    )
    compatibilities: Mapped[list["ProductCompatibility"]] = relationship(
        back_populates="product",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        CheckConstraint("price >= 0", name="products_price_positive"),
        CheckConstraint("original_price >= 0", name="products_original_price_positive"),
        CheckConstraint("cost_price IS NULL OR cost_price >= 0", name="products_cost_price_positive"),
        CheckConstraint("stock_quantity >= 0", name="products_stock_non_negative"),
        CheckConstraint("min_stock_level >= 0", name="products_min_stock_non_negative"),
        CheckConstraint("tax_rate >= 0 AND tax_rate <= 100", name="products_tax_rate_valid"),
        Index("uq_products_sku", "sku", unique=True, postgresql_where=text("deleted_at IS NULL")),
        Index("uq_products_slug", "slug", unique=True, postgresql_where=text("deleted_at IS NULL")),
        Index("idx_products_brand", "brand_id", postgresql_where=text("deleted_at IS NULL")),
        Index("idx_products_category", "category_id", postgresql_where=text("deleted_at IS NULL")),
        Index("idx_products_active", "is_active", postgresql_where=text("deleted_at IS NULL")),
        Index(
            "idx_products_featured",
            "is_featured",
            postgresql_where=text("deleted_at IS NULL AND is_active = TRUE"),
        ),
        Index("idx_products_price", "price", postgresql_where=text("deleted_at IS NULL")),
        Index("idx_products_stock", "stock_quantity", postgresql_where=text("deleted_at IS NULL")),
        Index("idx_products_tags", "tags", postgresql_using="gin"),
    )


class ProductImage(Base, UUIDPrimaryKeyMixin):
    """Images belonging to a product."""

    __tablename__ = "product_images"

    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
    )
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    alt_text: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    product: Mapped["Product"] = relationship(back_populates="images")

    __table_args__ = (
        Index("idx_product_images_product", "product_id"),
        Index(
            "uq_product_images_primary",
            "product_id",
            unique=True,
            postgresql_where=text("is_primary = TRUE"),
        ),
    )


class ProductSpecification(Base, UUIDPrimaryKeyMixin):
    """Key-value technical specification for a product."""

    __tablename__ = "product_specifications"

    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[str] = mapped_column(String(500), nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_filterable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    product: Mapped["Product"] = relationship(back_populates="specifications")

    __table_args__ = (
        Index("idx_product_specifications_product", "product_id"),
        Index("uq_product_specifications_name", "product_id", "name", unique=True),
    )


class ProductCompatibility(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Many-to-many compatibility mapping between products and motorcycles."""

    __tablename__ = "product_compatibilities"

    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
    )
    bike_brand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("bike_brands.id", ondelete="CASCADE"),
        nullable=False,
    )
    bike_model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("bike_models.id", ondelete="CASCADE"),
        nullable=False,
    )
    bike_year_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("bike_years.id", ondelete="CASCADE"),
        nullable=False,
    )
    bike_variant_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("bike_variants.id", ondelete="CASCADE"),
        nullable=True,
    )
    year_from: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    year_to: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    compatibility: Mapped[CompatibilityStatus] = mapped_column(
        pg_enum(CompatibilityStatus, "compatibility_status"),
        nullable=False,
        default=CompatibilityStatus.UNVERIFIED,
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    verified_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    verified_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    product: Mapped["Product"] = relationship(back_populates="compatibilities")
    bike_brand: Mapped["BikeBrand"] = relationship()
    bike_model: Mapped["BikeModel"] = relationship()
    bike_year: Mapped["BikeYear"] = relationship()
    bike_variant: Mapped[Optional["BikeVariant"]] = relationship()

    __table_args__ = (
        Index("idx_product_compatibilities_product", "product_id"),
        Index(
            "idx_product_compatibilities_bike",
            "bike_brand_id",
            "bike_model_id",
            "bike_year_id",
            "bike_variant_id",
        ),
        Index(
            "uq_product_compatibilities_unique",
            "product_id",
            "bike_brand_id",
            "bike_model_id",
            "bike_year_id",
            "bike_variant_id",
            unique=True,
            postgresql_where=text("bike_variant_id IS NOT NULL"),
        ),
        Index(
            "uq_product_compatibilities_unique_novar",
            "product_id",
            "bike_brand_id",
            "bike_model_id",
            "bike_year_id",
            unique=True,
            postgresql_where=text("bike_variant_id IS NULL"),
        ),
    )
