"""
Content, notifications, shipping, tax, settings, CMS, contact, and audit ORM models.
"""
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import (
    Boolean,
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
from sqlalchemy.dialects.postgresql import ARRAY, INET, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import (
    Base,
    SoftDeleteMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    pg_enum,
)
from app.models.enums import BannerPosition, NotificationType


class Banner(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """Promotional banners across storefront placements."""

    __tablename__ = "banners"

    title: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    subtitle: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    image_url: Mapped[str] = mapped_column(String(500), nullable=False)
    mobile_image_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    link_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    link_text: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    position: Mapped[BannerPosition] = mapped_column(
        pg_enum(BannerPosition, "banner_position"),
        nullable=False,
        default=BannerPosition.HOME_HERO,
    )
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    valid_from: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    valid_until: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    target_audience: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    background_color: Mapped[Optional[str]] = mapped_column(String(7), nullable=True)
    text_color: Mapped[Optional[str]] = mapped_column(String(7), nullable=True)

    __table_args__ = (
        Index(
            "idx_banners_position_active",
            "position",
            "is_active",
            "valid_from",
            "valid_until",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )


class Notification(Base, UUIDPrimaryKeyMixin):
    """In-app user notifications."""

    __tablename__ = "notifications"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[NotificationType] = mapped_column(
        pg_enum(NotificationType, "notification_type"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    link_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    image_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    read_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "metadata", JSONB, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("idx_notifications_user", "user_id", "is_read", "created_at"),
        Index("idx_notifications_type", "type", "created_at"),
    )


class EmailLog(Base, UUIDPrimaryKeyMixin):
    """Audit log of outbound emails."""

    __tablename__ = "email_logs"

    to_email: Mapped[str] = mapped_column(String(255), nullable=False)
    to_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    template_name: Mapped[str] = mapped_column(String(100), nullable=False)
    subject: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        "metadata", JSONB, nullable=True
    )
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("idx_email_logs_email", "to_email", "created_at"),
        Index("idx_email_logs_status", "status", "created_at"),
        Index("idx_email_logs_template", "template_name", "created_at"),
    )


class ShippingZone(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Regional shipping pricing and ETA rules."""

    __tablename__ = "shipping_zones"

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    states: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text), nullable=True)
    cities: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text), nullable=True)
    pincodes: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text), nullable=True)
    base_shipping_cost: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("99.00")
    )
    free_shipping_threshold: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("1999.00")
    )
    express_shipping_cost: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("149.00")
    )
    express_free_threshold: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    estimated_days_min: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    estimated_days_max: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    cod_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    __table_args__ = (Index("idx_shipping_zones_active", "is_active", "priority"),)


class ServiceablePostcode(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """PIN code serviceability and delivery ETA rules."""

    __tablename__ = "serviceable_postcodes"

    pincode: Mapped[str] = mapped_column(String(10), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    state: Mapped[str] = mapped_column(String(100), nullable=False)
    shipping_zone_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("shipping_zones.id", ondelete="SET NULL"), nullable=True
    )
    is_serviceable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    delivery_days_min: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    delivery_days_max: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    cod_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    __table_args__ = (
        Index("uq_serviceable_postcodes_pincode", "pincode", unique=True),
        Index("idx_serviceable_postcodes_zone", "shipping_zone_id"),
        Index("idx_serviceable_postcodes_serviceable", "is_serviceable"),
    )


class TaxSetting(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """GST/tax rate configuration."""

    __tablename__ = "tax_settings"

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    hsn_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    valid_from: Mapped[date] = mapped_column(Date, server_default=text("CURRENT_DATE"), nullable=False)
    valid_until: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    __table_args__ = (
        Index(
            "uq_tax_settings_default",
            "is_default",
            unique=True,
            postgresql_where=text("is_default = TRUE"),
        ),
    )


class StoreSetting(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Key-value JSONB store configuration."""

    __tablename__ = "store_settings"

    key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    value: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_public: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class BusinessInfo(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Legal business/invoice registration metadata."""

    __tablename__ = "business_info"

    key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    value: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class CMSPage(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """CMS pages managed via /admin/content and served on /about, /support, etc."""

    __tablename__ = "cms_pages"

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    excerpt: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    meta_title: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    meta_description: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    is_published: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (
        Index("uq_cms_pages_slug", "slug", unique=True, postgresql_where=text("deleted_at IS NULL")),
    )


class ContactInquiry(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Customer support / contact form submissions."""

    __tablename__ = "contact_inquiries"

    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    subject: Mapped[str] = mapped_column(String(200), nullable=False, default="General Inquiry")
    message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="open")
    admin_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditLog(Base, UUIDPrimaryKeyMixin):
    """System-wide immutable audit trail for admin and critical operations."""

    __tablename__ = "audit_logs"

    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)
    old_values: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    new_values: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(INET, nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    request_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("idx_audit_logs_user", "user_id", "created_at"),
        Index("idx_audit_logs_resource", "resource_type", "resource_id", "created_at"),
        Index("idx_audit_logs_action", "action", "created_at"),
        Index("idx_audit_logs_request", "request_id"),
    )


class IdempotencyKey(Base, UUIDPrimaryKeyMixin):
    """Idempotency key store preventing duplicate order creation."""

    __tablename__ = "idempotency_keys"

    key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    request_method: Mapped[str] = mapped_column(String(10), nullable=False)
    request_path: Mapped[str] = mapped_column(String(500), nullable=False)
    request_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    request_body: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    response_status: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    response_body: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("idx_idempotency_keys_user", "user_id", "created_at"),
        Index("idx_idempotency_keys_expires", "expires_at"),
    )


class OutboxEvent(Base, UUIDPrimaryKeyMixin):
    """Transactional outbox for reliable async event publishing."""

    __tablename__ = "outbox_events"

    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    aggregate_type: Mapped[str] = mapped_column(String(100), nullable=False)
    aggregate_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index(
            "idx_outbox_events_unprocessed",
            "created_at",
            postgresql_where=text("processed_at IS NULL"),
        ),
        Index("idx_outbox_events_aggregate", "aggregate_type", "aggregate_id"),
    )
