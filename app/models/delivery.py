"""
Delivery assignments, attempts, verification OTPs, proofs, and COD cash settlements.
"""
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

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
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum
from app.models.enums import DeliveryFailureReason


class DeliveryAssignment(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Order assigned to a delivery partner."""

    __tablename__ = "delivery_assignments"

    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    delivery_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    assigned_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="assigned")
    pickup_warehouse_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="SET NULL"), nullable=True
    )
    pickup_confirmed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    out_for_delivery_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    delivered_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    failed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    failure_reason: Mapped[Optional[DeliveryFailureReason]] = mapped_column(
        pg_enum(DeliveryFailureReason, "delivery_failure_reason"), nullable=True
    )
    failure_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    rescheduled_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    rescheduled_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    order = relationship("Order", back_populates="delivery_assignment")
    delivery_user = relationship("User", foreign_keys=[delivery_user_id])
    attempts: Mapped[list["DeliveryAttempt"]] = relationship(
        back_populates="assignment", cascade="all, delete-orphan"
    )
    otps: Mapped[list["DeliveryOTP"]] = relationship(
        back_populates="assignment", cascade="all, delete-orphan"
    )
    proofs: Mapped[list["DeliveryProof"]] = relationship(
        back_populates="assignment", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("idx_delivery_assignments_order", "order_id"),
        Index("idx_delivery_assignments_delivery_user", "delivery_user_id", "status"),
        Index("idx_delivery_assignments_status", "status"),
    )


class DeliveryAttempt(Base, UUIDPrimaryKeyMixin):
    """Attempt history for a delivery assignment."""

    __tablename__ = "delivery_attempts"

    assignment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("delivery_assignments.id", ondelete="CASCADE"), nullable=False
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    attempted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    status: Mapped[str] = mapped_column(String(50), nullable=False)
    failure_reason: Mapped[Optional[DeliveryFailureReason]] = mapped_column(
        pg_enum(DeliveryFailureReason, "delivery_failure_reason"), nullable=True
    )
    failure_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    customer_contacted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    contact_method: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    latitude: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 8), nullable=True)
    longitude: Mapped[Optional[Decimal]] = mapped_column(Numeric(11, 8), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    assignment: Mapped["DeliveryAssignment"] = relationship(back_populates="attempts")

    __table_args__ = (
        Index("idx_delivery_attempts_assignment", "assignment_id", "attempt_number"),
    )


class DeliveryOTP(Base, UUIDPrimaryKeyMixin):
    """Hashed OTP generated when order goes out for delivery."""

    __tablename__ = "delivery_otps"

    assignment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("delivery_assignments.id", ondelete="CASCADE"), nullable=False
    )
    otp_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    sent_to_phone: Mapped[str] = mapped_column(String(20), nullable=False)
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)

    assignment: Mapped["DeliveryAssignment"] = relationship(back_populates="otps")

    __table_args__ = (
        Index(
            "idx_delivery_otps_assignment",
            "assignment_id",
            postgresql_where=text("verified_at IS NULL"),
        ),
        Index(
            "idx_delivery_otps_expires",
            "expires_at",
            postgresql_where=text("verified_at IS NULL"),
        ),
    )


class DeliveryProof(Base, UUIDPrimaryKeyMixin):
    """Photo, signature, or OTP proof of delivery."""

    __tablename__ = "delivery_proofs"

    assignment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("delivery_assignments.id", ondelete="CASCADE"), nullable=False
    )
    proof_type: Mapped[str] = mapped_column(String(50), nullable=False)
    file_url: Mapped[str] = mapped_column(String(500), nullable=False)
    file_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    file_size: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    latitude: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 8), nullable=True)
    longitude: Mapped[Optional[Decimal]] = mapped_column(Numeric(11, 8), nullable=True)
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    uploaded_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    assignment: Mapped["DeliveryAssignment"] = relationship(back_populates="proofs")

    __table_args__ = (Index("idx_delivery_proofs_assignment", "assignment_id"),)


class CashSettlement(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Periodic COD cash reconciliation for delivery personnel."""

    __tablename__ = "cash_settlements"

    delivery_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    settlement_number: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    total_collected: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )
    total_refunded: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )
    net_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending")
    verified_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    payment_reference: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    items: Mapped[list["CashSettlementItem"]] = relationship(
        back_populates="settlement", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("idx_cash_settlements_delivery_user", "delivery_user_id", "period_start"),
        Index("idx_cash_settlements_status", "status"),
    )


class CashSettlementItem(Base, UUIDPrimaryKeyMixin):
    """Order line included in a COD cash settlement."""

    __tablename__ = "cash_settlement_items"

    settlement_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cash_settlements.id", ondelete="CASCADE"), nullable=False
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False
    )
    assignment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("delivery_assignments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    collected_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    refunded_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )
    net_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    settlement: Mapped["CashSettlement"] = relationship(back_populates="items")

    __table_args__ = (Index("idx_cash_settlement_items_settlement", "settlement_id"),)
