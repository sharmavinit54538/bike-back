"""pg_functions_and_views

Revision ID: 63fad2339b59
Revises: b8b20b3385a0
Create Date: 2026-12-18 12:50:54.773360
"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '63fad2339b59'
down_revision: Union[str, None] = 'b8b20b3385a0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPDATED_AT_TABLES = [
    "users", "customer_profiles", "delivery_profiles", "addresses",
    "categories", "brands", "bike_brands", "bike_models", "bike_years", "bike_variants",
    "customer_bikes", "products", "product_compatibilities",
    "warehouses", "suppliers", "inventory", "coupons", "carts", "cart_items",
    "wishlists", "orders", "payments", "delivery_assignments", "cash_settlements",
    "returns", "refunds", "reviews", "banners", "shipping_zones",
    "serviceable_postcodes", "tax_settings", "store_settings", "business_info",
    "cms_pages", "contact_inquiries",
]


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gin")

    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_products_search ON products USING GIN (
            to_tsvector(
                'english',
                COALESCE(name, '') || ' ' || COALESCE(description, '') || ' ' ||
                COALESCE(short_description, '') || ' ' || COALESCE(sku, '') || ' ' ||
                COALESCE(oem_part_number, '')
            )
        ) WHERE deleted_at IS NULL
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION update_updated_at_column()
        RETURNS TRIGGER AS $$
        BEGIN
            NEW.updated_at = NOW();
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )

    for tbl in UPDATED_AT_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS update_{tbl}_updated_at ON {tbl}")
        op.execute(
            f"""
            CREATE TRIGGER update_{tbl}_updated_at
            BEFORE UPDATE ON {tbl}
            FOR EACH ROW EXECUTE FUNCTION update_updated_at_column()
            """
        )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION generate_order_number()
        RETURNS VARCHAR(30) AS $$
        DECLARE
            year_part VARCHAR(4) := TO_CHAR(NOW() AT TIME ZONE 'Asia/Kolkata', 'YYYY');
            seq_num INTEGER;
        BEGIN
            SELECT COALESCE(MAX(CAST(SPLIT_PART(order_number, '-', 3) AS INTEGER)), 0) + 1
            INTO seq_num
            FROM orders
            WHERE order_number LIKE 'ORD-' || year_part || '-%';
            RETURN 'ORD-' || year_part || '-' || LPAD(seq_num::TEXT, 4, '0');
        END;
        $$ LANGUAGE plpgsql
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION generate_return_number()
        RETURNS VARCHAR(30) AS $$
        DECLARE
            year_part VARCHAR(4) := TO_CHAR(NOW() AT TIME ZONE 'Asia/Kolkata', 'YYYY');
            seq_num INTEGER;
        BEGIN
            SELECT COALESCE(MAX(CAST(SPLIT_PART(return_number, '-', 3) AS INTEGER)), 0) + 1
            INTO seq_num
            FROM returns
            WHERE return_number LIKE 'RET-' || year_part || '-%';
            RETURN 'RET-' || year_part || '-' || LPAD(seq_num::TEXT, 4, '0');
        END;
        $$ LANGUAGE plpgsql
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION generate_settlement_number()
        RETURNS VARCHAR(30) AS $$
        DECLARE
            year_part VARCHAR(4) := TO_CHAR(NOW() AT TIME ZONE 'Asia/Kolkata', 'YYYY');
            seq_num INTEGER;
        BEGIN
            SELECT COALESCE(MAX(CAST(SPLIT_PART(settlement_number, '-', 3) AS INTEGER)), 0) + 1
            INTO seq_num
            FROM cash_settlements
            WHERE settlement_number LIKE 'SET-' || year_part || '-%';
            RETURN 'SET-' || year_part || '-' || LPAD(seq_num::TEXT, 4, '0');
        END;
        $$ LANGUAGE plpgsql
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION generate_refund_number()
        RETURNS VARCHAR(30) AS $$
        DECLARE
            year_part VARCHAR(4) := TO_CHAR(NOW() AT TIME ZONE 'Asia/Kolkata', 'YYYY');
            seq_num INTEGER;
        BEGIN
            SELECT COALESCE(MAX(CAST(SPLIT_PART(refund_number, '-', 3) AS INTEGER)), 0) + 1
            INTO seq_num
            FROM refunds
            WHERE refund_number LIKE 'REF-' || year_part || '-%';
            RETURN 'REF-' || year_part || '-' || LPAD(seq_num::TEXT, 4, '0');
        END;
        $$ LANGUAGE plpgsql
        """
    )

    op.execute(
        """
        CREATE MATERIALIZED VIEW IF NOT EXISTS mv_daily_sales AS
        SELECT
            DATE(created_at AT TIME ZONE 'Asia/Kolkata') AS sale_date,
            COUNT(*) AS total_orders,
            COALESCE(SUM(total_amount), 0) AS total_revenue,
            COALESCE(AVG(total_amount), 0) AS avg_order_value,
            COUNT(DISTINCT user_id) AS unique_customers,
            SUM(CASE WHEN payment_method = 'cod' THEN 1 ELSE 0 END) AS cod_orders,
            COALESCE(SUM(CASE WHEN payment_method = 'cod' THEN total_amount ELSE 0 END), 0) AS cod_revenue
        FROM orders
        WHERE deleted_at IS NULL
        GROUP BY DATE(created_at AT TIME ZONE 'Asia/Kolkata')
        """
    )
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_mv_daily_sales_date ON mv_daily_sales (sale_date)")

    op.execute(
        """
        CREATE MATERIALIZED VIEW IF NOT EXISTS mv_product_performance AS
        SELECT
            p.id AS product_id,
            p.name,
            p.sku,
            p.brand_id,
            p.category_id,
            COALESCE(SUM(oi.quantity), 0) AS total_quantity_sold,
            COALESCE(SUM(oi.total_price), 0) AS total_revenue,
            COALESCE(COUNT(DISTINCT oi.order_id), 0) AS order_count,
            COALESCE(AVG(r.rating), 0) AS avg_rating,
            COALESCE(COUNT(r.id), 0) AS review_count
        FROM products p
        LEFT JOIN order_items oi ON p.id = oi.product_id
        LEFT JOIN orders o ON oi.order_id = o.id AND o.deleted_at IS NULL AND o.status NOT IN ('cancelled', 'returned')
        LEFT JOIN reviews r ON p.id = r.product_id AND r.deleted_at IS NULL AND r.is_approved = TRUE
        WHERE p.deleted_at IS NULL
        GROUP BY p.id, p.name, p.sku, p.brand_id, p.category_id
        """
    )
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_mv_product_performance_id ON mv_product_performance (product_id)")


def downgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW IF EXISTS mv_product_performance")
    op.execute("DROP MATERIALIZED VIEW IF EXISTS mv_daily_sales")
    op.execute("DROP FUNCTION IF EXISTS generate_refund_number()")
    op.execute("DROP FUNCTION IF EXISTS generate_settlement_number()")
    op.execute("DROP FUNCTION IF EXISTS generate_return_number()")
    op.execute("DROP FUNCTION IF EXISTS generate_order_number()")
    op.execute("DROP FUNCTION IF EXISTS update_updated_at_column() CASCADE")
    op.execute("DROP INDEX IF EXISTS idx_products_search")
