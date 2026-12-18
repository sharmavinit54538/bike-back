"""
Coupons, shopping carts, saved-for-later items, and wishlists ORM models.
"""
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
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
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import (
    Base,
    SoftDeleteMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    pg_enum,
)
from app.models.enums import CouponType


def _default_cart_expiry() -> datetime:
    return datetime.now(timezone.utc) + timedelta(days=30)


class Coupon(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """Promotional discount coupons."""

    __tablename__ = "coupons"

    code: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    type: Mapped[CouponType] = mapped_column(pg_enum(CouponType, "coupon_type"), nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    min_order_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )
    max_discount_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    valid_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    usage_limit: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    used_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    per_user_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    applicable_categories: Mapped[Optional[list[uuid.UUID]]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=True
    )
    applicable_brands: Mapped[Optional[list[uuid.UUID]]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=True
    )
    applicable_products: Mapped[Optional[list[uuid.UUID]]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=True
    )
    excluded_categories: Mapped[Optional[list[uuid.UUID]]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=True
    )
    excluded_brands: Mapped[Optional[list[uuid.UUID]]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=True
    )
    excluded_products: Mapped[Optional[list[uuid.UUID]]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=True
    )
    new_users_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    __table_args__ = (
        CheckConstraint(
            "(type = 'percentage' AND value > 0 AND value <= 100) OR (type = 'fixed' AND value > 0)",
            name="coupons_percentage",
        ),
        CheckConstraint("valid_until > valid_from", name="coupons_valid_dates"),
        CheckConstraint("usage_limit IS NULL OR usage_limit > 0", name="coupons_usage_limit"),
        Index("uq_coupons_code", "code", unique=True, postgresql_where=text("deleted_at IS NULL")),
        Index(
            "idx_coupons_active",
            "is_active",
            "valid_from",
            "valid_until",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )


class CouponUsage(Base, UUIDPrimaryKeyMixin):
    """Per-user per-order coupon redemption log."""

    __tablename__ = "coupon_usages"

    coupon_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("coupons.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    order_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="SET NULL"), nullable=True
    )
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("idx_coupon_usages_coupon", "coupon_id"),
        Index("idx_coupon_usages_user", "user_id"),
        Index("uq_coupon_usages_coupon_user_order", "coupon_id", "user_id", "order_id", unique=True),
    )


class Cart(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Shopping cart supporting authenticated users and anonymous session IDs."""

    __tablename__ = "carts"

    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    session_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    coupon_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("coupons.id", ondelete="SET NULL"), nullable=True
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_default_cart_expiry, nullable=False
    )

    items: Mapped[list["CartItem"]] = relationship(
        back_populates="cart", cascade="all, delete-orphan"
    )
    saved_items: Mapped[list["SavedForLaterItem"]] = relationship(
        back_populates="cart", cascade="all, delete-orphan"
    )
    coupon: Mapped[Optional["Coupon"]] = relationship()

    __table_args__ = (
        Index("idx_carts_user", "user_id", postgresql_where=text("user_id IS NOT NULL")),
        Index("idx_carts_session", "session_id", postgresql_where=text("session_id IS NOT NULL")),
        Index("idx_carts_expires", "expires_at"),
    )


class CartItem(Base, UUIDPrimaryKeyMixin):
    """Cart line item."""

    __tablename__ = "cart_items"

    cart_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("carts.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    price_at_add: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    selected_variant: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    cart: Mapped["Cart"] = relationship(back_populates="items")
    product = relationship("Product")

    __table_args__ = (
        Index("uq_cart_items_cart_product", "cart_id", "product_id", unique=True),
        Index("idx_cart_items_product", "product_id"),
    )


class SavedForLaterItem(Base, UUIDPrimaryKeyMixin):
    """Products saved for later inside a user's cart."""

    __tablename__ = "saved_for_later_items"

    cart_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("carts.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    cart: Mapped["Cart"] = relationship(back_populates="saved_items")
    product = relationship("Product")

    __table_args__ = (
        Index("uq_saved_for_later_cart_product", "cart_id", "product_id", unique=True),
    )


class Wishlist(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Customer wishlist container."""

    __tablename__ = "wishlists"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )

    items: Mapped[list["WishlistItem"]] = relationship(
        back_populates="wishlist", cascade="all, delete-orphan"
    )


class WishlistItem(Base, UUIDPrimaryKeyMixin):
    """Product saved in customer's wishlist."""

    __tablename__ = "wishlist_items"

    wishlist_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("wishlists.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    wishlist: Mapped["Wishlist"] = relationship(back_populates="items")
    product = relationship("Product")

    __table_args__ = (
        Index("uq_wishlist_items_wishlist_product", "wishlist_id", "product_id", unique=True),
        Index("idx_wishlist_items_product", "product_id"),
    )
