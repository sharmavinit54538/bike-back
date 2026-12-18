"""fix_now_defaults_and_uuid

Revision ID: 75f1eb7032e4
Revises: 63fad2339b59
Create Date: 2026-12-18 13:06:00.000000
"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '75f1eb7032e4'
down_revision: Union[str, None] = '63fad2339b59'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NOW_DEFAULT_COLUMNS = [
    ("coupons", "valid_from"),
    ("email_logs", "created_at"),
    ("otp_challenges", "created_at"),
    ("outbox_events", "created_at"),
    ("carts", "expires_at"),
    ("idempotency_keys", "created_at"),
    ("password_reset_tokens", "created_at"),
    ("refresh_sessions", "created_at"),
    ("coupon_usages", "created_at"),
    ("audit_logs", "created_at"),
    ("cart_items", "added_at"),
    ("cart_items", "updated_at"),
    ("inventory_reservations", "created_at"),
    ("inventory_transactions", "created_at"),
    ("notifications", "created_at"),
    ("saved_for_later_items", "added_at"),
    ("wishlist_items", "added_at"),
    ("delivery_assignments", "assigned_at"),
    ("delivery_attempts", "attempted_at"),
    ("delivery_otps", "sent_at"),
    ("delivery_proofs", "captured_at"),
    ("cash_settlement_items", "created_at"),
    ("order_addresses", "created_at"),
    ("order_items", "created_at"),
    ("order_status_history", "created_at"),
    ("payment_transactions", "created_at"),
    ("product_compatibilities", "created_at"),
    ("product_images", "created_at"),
    ("product_specifications", "created_at"),
    ("return_items", "created_at"),
    ("review_images", "created_at"),
]


def upgrade() -> None:
    op.execute("ALTER TABLE product_images ALTER COLUMN id SET DEFAULT gen_random_uuid()")
    for table_name, col_name in NOW_DEFAULT_COLUMNS:
        op.execute(f"ALTER TABLE {table_name} ALTER COLUMN {col_name} SET DEFAULT now()")


def downgrade() -> None:
    op.execute("ALTER TABLE product_images ALTER COLUMN id DROP DEFAULT")
