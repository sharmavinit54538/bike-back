# Database Design Document

## PostgreSQL Database Schema for MotoParts

**Database:** `motoparts`
**Extensions:** `uuid-ossp`, `pgcrypto`, `pg_trgm`, `btree_gin`

---

## 1. Naming Conventions

| Element | Convention | Example |
|---------|------------|---------|
| Tables | snake_case, plural | `customer_profiles` |
| Columns | snake_case | `created_at` |
| Primary Keys | `id` (UUID) | `id UUID PRIMARY KEY` |
| Foreign Keys | `{table}_id` | `user_id` |
| Indexes | `idx_{table}_{columns}` | `idx_orders_user_id_status` |
| Unique Constraints | `uq_{table}_{columns}` | `uq_users_email` |
| Check Constraints | `ck_{table}_{condition}` | `ck_products_price_positive` |
| Enum Types | `{domain}_{name}` | `order_status` |

---

## 2. Custom Enum Types

```sql
-- User roles
CREATE TYPE user_role AS ENUM ('customer', 'admin', 'delivery');

-- User status
CREATE TYPE user_status AS ENUM ('active', 'inactive', 'blocked', 'pending_verification');

-- Order statuses (strict state machine)
CREATE TYPE order_status AS ENUM (
    'pending',
    'confirmed',
    'processing',
    'packed',
    'ready_for_pickup',
    'assigned',
    'picked_up',
    'out_for_delivery',
    'delivered',
    'delivery_failed',
    'rescheduled',
    'cancelled',
    'return_requested',
    'return_approved',
    'return_rejected',
    'return_picked_up',
    'returned'
);

-- Payment methods
CREATE TYPE payment_method AS ENUM ('upi', 'card', 'netbanking', 'cod');

-- Payment statuses
CREATE TYPE payment_status AS ENUM ('pending', 'paid', 'failed', 'cancelled', 'partially_refunded', 'refunded');

-- Address types
CREATE TYPE address_type AS ENUM ('home', 'work', 'other');

-- Compatibility status
CREATE TYPE compatibility_status AS ENUM ('confirmed', 'unverified', 'incompatible');

-- Product classification
CREATE TYPE product_classification AS ENUM ('genuine_oem', 'aftermarket');

-- Inventory transaction types
CREATE TYPE inventory_transaction_type AS ENUM (
    'purchase', 'sale', 'return', 'adjustment', 'damage', 'transfer',
    'reservation', 'reservation_release', 'reservation_fulfill'
);

-- Delivery attempt reasons
CREATE TYPE delivery_failure_reason AS ENUM (
    'customer_unavailable',
    'incorrect_address',
    'customer_refused',
    'payment_failed',
    'access_denied',
    'vehicle_breakdown',
    'weather',
    'other'
);

-- Return reasons
CREATE TYPE return_reason AS ENUM (
    'defective',
    'wrong_item',
    'not_as_described',
    'changed_mind',
    'size_fit_issue',
    'damaged_in_transit',
    'missing_parts',
    'other'
);

-- Return status
CREATE TYPE return_status AS ENUM (
    'requested',
    'approved',
    'rejected',
    'pickup_scheduled',
    'picked_up',
    'inspection_pending',
    'completed',
    'cancelled'
);

-- Refund status
CREATE TYPE refund_status AS ENUM ('pending', 'processing', 'completed', 'failed', 'cancelled');

-- Notification types
CREATE TYPE notification_type AS ENUM ('order', 'promotion', 'system', 'review', 'delivery', 'payment', 'return');

-- OTP purpose
CREATE TYPE otp_purpose AS ENUM ('customer_login', 'customer_register', 'delivery_verification', 'password_reset', 'email_verification');

-- Coupon types
CREATE TYPE coupon_type AS ENUM ('percentage', 'fixed');

-- Banner positions
CREATE TYPE banner_position AS ENUM ('home_hero', 'category_top', 'product_page', 'cart_drawer', 'checkout');
```

---

## 3. Core Tables

### 3.1 Users Table (Unified Authentication)
```sql
CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    email VARCHAR(255) NOT NULL,
    email_normalized VARCHAR(255) GENERATED ALWAYS AS (LOWER(TRIM(email))) STORED,
    password_hash VARCHAR(255),  -- NULL for customer (OTP only)
    role user_role NOT NULL DEFAULT 'customer',
    status user_status NOT NULL DEFAULT 'pending_verification',
    email_verified BOOLEAN NOT NULL DEFAULT FALSE,
    phone VARCHAR(20),
    phone_verified BOOLEAN NOT NULL DEFAULT FALSE,
    name VARCHAR(100),
    avatar_url VARCHAR(500),
    last_login_at TIMESTAMPTZ,
    failed_login_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE UNIQUE INDEX uq_users_email ON users (email_normalized) WHERE deleted_at IS NULL;
CREATE INDEX idx_users_role_status ON users (role, status) WHERE deleted_at IS NULL;
CREATE INDEX idx_users_email_verified ON users (email_verified) WHERE deleted_at IS NULL;
```

### 3.2 Customer Profiles
```sql
CREATE TABLE customer_profiles (
    user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    date_of_birth DATE,
    gender VARCHAR(20),
    referral_code VARCHAR(20) UNIQUE,
    referred_by UUID REFERENCES customer_profiles(user_id),
    total_orders INTEGER NOT NULL DEFAULT 0,
    total_spent DECIMAL(12,2) NOT NULL DEFAULT 0,
    loyalty_points INTEGER NOT NULL DEFAULT 0,
    marketing_opt_in BOOLEAN NOT NULL DEFAULT FALSE,
    sms_opt_in BOOLEAN NOT NULL DEFAULT FALSE,
    whatsapp_opt_in BOOLEAN NOT NULL DEFAULT FALSE,
    preferred_language VARCHAR(10) DEFAULT 'en',
    timezone VARCHAR(50) DEFAULT 'Asia/Kolkata',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

### 3.3 Delivery Profiles
```sql
CREATE TABLE delivery_profiles (
    user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    employee_id VARCHAR(20) NOT NULL UNIQUE,
    phone VARCHAR(20) NOT NULL,
    vehicle_type VARCHAR(50),
    vehicle_number VARCHAR(20),
    license_number VARCHAR(30),
    license_expiry DATE,
    aadhaar_number VARCHAR(14),  -- Encrypted
    pan_number VARCHAR(10),      -- Encrypted
    bank_account_number VARCHAR(20),  -- Encrypted
    bank_ifsc VARCHAR(11),
    bank_account_holder VARCHAR(100),
    emergency_contact_name VARCHAR(100),
    emergency_contact_phone VARCHAR(20),
    current_latitude DECIMAL(10,8),
    current_longitude DECIMAL(11,8),
    last_location_update TIMESTAMPTZ,
    is_available BOOLEAN NOT NULL DEFAULT TRUE,
    current_order_id UUID,  -- Reference to assigned order
    rating DECIMAL(3,2) DEFAULT 5.00,
    total_deliveries INTEGER NOT NULL DEFAULT 0,
    successful_deliveries INTEGER NOT NULL DEFAULT 0,
    failed_deliveries INTEGER NOT NULL DEFAULT 0,
    on_time_deliveries INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE INDEX idx_delivery_profiles_available ON delivery_profiles (is_available) WHERE deleted_at IS NULL;
```

### 3.4 Addresses
```sql
CREATE TABLE addresses (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    type address_type NOT NULL DEFAULT 'home',
    name VARCHAR(100) NOT NULL,
    phone VARCHAR(20) NOT NULL,
    address_line_1 VARCHAR(255) NOT NULL,
    address_line_2 VARCHAR(255),
    landmark VARCHAR(100),
    city VARCHAR(100) NOT NULL,
    district VARCHAR(100),
    state VARCHAR(100) NOT NULL,
    country VARCHAR(100) NOT NULL DEFAULT 'India',
    pincode VARCHAR(10) NOT NULL,
    latitude DECIMAL(10,8),
    longitude DECIMAL(11,8),
    is_default BOOLEAN NOT NULL DEFAULT FALSE,
    delivery_instructions TEXT,
    is_serviceable BOOLEAN,  -- Cached serviceability check
    serviceability_checked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE INDEX idx_addresses_user_id ON addresses (user_id) WHERE deleted_at IS NULL;
CREATE INDEX idx_addresses_pincode ON addresses (pincode) WHERE deleted_at IS NULL;
CREATE INDEX idx_addresses_default ON addresses (user_id, is_default) WHERE deleted_at IS NULL AND is_default = TRUE;

-- Ensure only one default address per user per type
CREATE UNIQUE INDEX uq_addresses_user_default_type ON addresses (user_id, type) WHERE deleted_at IS NULL AND is_default = TRUE;
```

### 3.5 OTP Challenges
```sql
CREATE TABLE otp_challenges (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    email VARCHAR(255) NOT NULL,
    email_normalized VARCHAR(255) GENERATED ALWAYS AS (LOWER(TRIM(email))) STORED,
    otp_hash VARCHAR(255) NOT NULL,  -- Argon2 hash of OTP
    purpose otp_purpose NOT NULL DEFAULT 'customer_login',
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 5,
    expires_at TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ,
    ip_address INET,
    user_agent TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_otp_challenges_email ON otp_challenges (email_normalized, purpose) WHERE consumed_at IS NULL;
CREATE INDEX idx_otp_challenges_expires ON otp_challenges (expires_at) WHERE consumed_at IS NULL;

-- Cleanup old challenges (run via pg_cron or background job)
-- DELETE FROM otp_challenges WHERE expires_at < NOW() - INTERVAL '1 day';
```

### 3.6 Refresh Sessions
```sql
CREATE TABLE refresh_sessions (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash VARCHAR(255) NOT NULL,  -- SHA-256 of refresh token
    device_info JSONB,
    ip_address INET,
    user_agent TEXT,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    replaced_by_session_id UUID REFERENCES refresh_sessions(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_used_at TIMESTAMPTZ
);

CREATE INDEX idx_refresh_sessions_user ON refresh_sessions (user_id) WHERE revoked_at IS NULL;
CREATE INDEX idx_refresh_sessions_token ON refresh_sessions (token_hash) WHERE revoked_at IS NULL;
CREATE INDEX idx_refresh_sessions_expires ON refresh_sessions (expires_at) WHERE revoked_at IS NULL;
```

### 3.7 Password Reset Tokens (Admin/Delivery)
```sql
CREATE TABLE password_reset_tokens (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash VARCHAR(255) NOT NULL,  -- SHA-256 of reset token
    expires_at TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ,
    ip_address INET,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_password_reset_tokens_user ON password_reset_tokens (user_id) WHERE consumed_at IS NULL;
CREATE INDEX idx_password_reset_tokens_expires ON password_reset_tokens (expires_at) WHERE consumed_at IS NULL;
```

---

## 4. Catalog Tables

### 4.1 Categories
```sql
CREATE TABLE categories (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(100) NOT NULL,
    slug VARCHAR(100) NOT NULL,
    description TEXT,
    image_url VARCHAR(500),
    icon VARCHAR(50),
    parent_id UUID REFERENCES categories(id) ON DELETE SET NULL,
    display_order INTEGER NOT NULL DEFAULT 0,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    meta_title VARCHAR(200),
    meta_description VARCHAR(500),
    meta_keywords TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE UNIQUE INDEX uq_categories_slug ON categories (slug) WHERE deleted_at IS NULL;
CREATE INDEX idx_categories_parent ON categories (parent_id) WHERE deleted_at IS NULL;
CREATE INDEX idx_categories_active ON categories (is_active) WHERE deleted_at IS NULL;
```

### 4.2 Brands (Part Brands)
```sql
CREATE TABLE brands (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(100) NOT NULL,
    slug VARCHAR(100) NOT NULL,
    logo_url VARCHAR(500),
    description TEXT,
    is_oem BOOLEAN NOT NULL DEFAULT FALSE,
    website_url VARCHAR(500),
    country_of_origin VARCHAR(100),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    display_order INTEGER NOT NULL DEFAULT 0,
    meta_title VARCHAR(200),
    meta_description VARCHAR(500),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE UNIQUE INDEX uq_brands_slug ON brands (slug) WHERE deleted_at IS NULL;
CREATE UNIQUE INDEX uq_brands_name ON brands (name) WHERE deleted_at IS NULL;
CREATE INDEX idx_brands_active ON brands (is_active) WHERE deleted_at IS NULL;
```

### 4.3 Bike Brands
```sql
CREATE TABLE bike_brands (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(100) NOT NULL,
    slug VARCHAR(100) NOT NULL,
    logo_url VARCHAR(500),
    description TEXT,
    country_of_origin VARCHAR(100),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    display_order INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE UNIQUE INDEX uq_bike_brands_slug ON bike_brands (slug) WHERE deleted_at IS NULL;
CREATE UNIQUE INDEX uq_bike_brands_name ON bike_brands (name) WHERE deleted_at IS NULL;
```

### 4.4 Bike Models
```sql
CREATE TABLE bike_models (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    bike_brand_id UUID NOT NULL REFERENCES bike_brands(id) ON DELETE CASCADE,
    name VARCHAR(100) NOT NULL,
    slug VARCHAR(100) NOT NULL,
    image_url VARCHAR(500),
    description TEXT,
    launch_year INTEGER,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    display_order INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE UNIQUE INDEX uq_bike_models_brand_slug ON bike_models (bike_brand_id, slug) WHERE deleted_at IS NULL;
CREATE INDEX idx_bike_models_brand ON bike_models (bike_brand_id) WHERE deleted_at IS NULL;
```

### 4.5 Bike Years
```sql
CREATE TABLE bike_years (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    bike_model_id UUID NOT NULL REFERENCES bike_models(id) ON DELETE CASCADE,
    year INTEGER NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    display_order INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE UNIQUE INDEX uq_bike_years_model_year ON bike_years (bike_model_id, year) WHERE deleted_at IS NULL;
CREATE INDEX idx_bike_years_model ON bike_years (bike_model_id) WHERE deleted_at IS NULL;
```

### 4.6 Bike Variants
```sql
CREATE TABLE bike_variants (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    bike_year_id UUID NOT NULL REFERENCES bike_years(id) ON DELETE CASCADE,
    name VARCHAR(100) NOT NULL,
    slug VARCHAR(100) NOT NULL,
    engine VARCHAR(100),
    cc INTEGER,
    fuel_type VARCHAR(50),  -- petrol, diesel, electric, hybrid
    transmission VARCHAR(50),
    image_url VARCHAR(500),
    description TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    display_order INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE UNIQUE INDEX uq_bike_variants_year_slug ON bike_variants (bike_year_id, slug) WHERE deleted_at IS NULL;
CREATE INDEX idx_bike_variants_year ON bike_variants (bike_year_id) WHERE deleted_at IS NULL;
```

### 4.7 Customer Bikes (Garage)
```sql
CREATE TABLE customer_bikes (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    bike_brand_id UUID NOT NULL REFERENCES bike_brands(id) ON DELETE RESTRICT,
    bike_model_id UUID NOT NULL REFERENCES bike_models(id) ON DELETE RESTRICT,
    bike_year_id UUID NOT NULL REFERENCES bike_years(id) ON DELETE RESTRICT,
    bike_variant_id UUID NOT NULL REFERENCES bike_variants(id) ON DELETE RESTRICT,
    is_primary BOOLEAN NOT NULL DEFAULT FALSE,
    nickname VARCHAR(100),
    purchase_date DATE,
    registration_number VARCHAR(20),
    chassis_number VARCHAR(50),
    engine_number VARCHAR(50),
    insurance_expiry DATE,
    pollution_cert_expiry DATE,
    last_service_date DATE,
    last_service_km INTEGER,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE INDEX idx_customer_bikes_user ON customer_bikes (user_id) WHERE deleted_at IS NULL;
CREATE INDEX idx_customer_bikes_primary ON customer_bikes (user_id, is_primary) WHERE deleted_at IS NULL AND is_primary = TRUE;

-- Ensure only one primary bike per user
CREATE UNIQUE INDEX uq_customer_bikes_user_primary ON customer_bikes (user_id) WHERE deleted_at IS NULL AND is_primary = TRUE;
```

### 4.8 Products
```sql
CREATE TABLE products (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    sku VARCHAR(50) NOT NULL,
    name VARCHAR(255) NOT NULL,
    slug VARCHAR(255) NOT NULL,
    short_description TEXT,
    description TEXT,
    brand_id UUID NOT NULL REFERENCES brands(id) ON DELETE RESTRICT,
    category_id UUID NOT NULL REFERENCES categories(id) ON DELETE RESTRICT,
    subcategory_id UUID REFERENCES categories(id) ON DELETE SET NULL,
    is_oem BOOLEAN NOT NULL DEFAULT FALSE,
    oem_part_number VARCHAR(100),
    manufacturer_part_number VARCHAR(100),
    barcode VARCHAR(50),
    hsn_code VARCHAR(20),
    tax_rate DECIMAL(5,2) NOT NULL DEFAULT 18.00,
    price DECIMAL(12,2) NOT NULL,  -- Selling price
    original_price DECIMAL(12,2) NOT NULL,  -- MRP
    cost_price DECIMAL(12,2),  -- Internal use only
    discount_percentage DECIMAL(5,2) GENERATED ALWAYS AS (
        CASE WHEN original_price > 0 THEN ROUND(((original_price - price) / original_price) * 100, 2) ELSE 0 END
    ) STORED,
    stock_quantity INTEGER NOT NULL DEFAULT 0,
    min_stock_level INTEGER NOT NULL DEFAULT 5,
    weight_grams INTEGER,
    dimensions JSONB,  -- {length, width, height} in mm
    warranty_months INTEGER NOT NULL DEFAULT 0,
    return_eligible BOOLEAN NOT NULL DEFAULT TRUE,
    return_window_days INTEGER NOT NULL DEFAULT 10,
    is_genuine_oem BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    is_featured BOOLEAN NOT NULL DEFAULT FALSE,
    is_best_seller BOOLEAN NOT NULL DEFAULT FALSE,
    is_new BOOLEAN NOT NULL DEFAULT FALSE,
    meta_title VARCHAR(200),
    meta_description VARCHAR(500),
    meta_keywords TEXT,
    tags TEXT[],  -- Array of tags
    rating DECIMAL(3,2) DEFAULT 0.00,
    review_count INTEGER NOT NULL DEFAULT 0,
    view_count INTEGER NOT NULL DEFAULT 0,
    purchase_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE UNIQUE INDEX uq_products_sku ON products (sku) WHERE deleted_at IS NULL;
CREATE UNIQUE INDEX uq_products_slug ON products (slug) WHERE deleted_at IS NULL;
CREATE INDEX idx_products_brand ON products (brand_id) WHERE deleted_at IS NULL;
CREATE INDEX idx_products_category ON products (category_id) WHERE deleted_at IS NULL;
CREATE INDEX idx_products_active ON products (is_active) WHERE deleted_at IS NULL;
CREATE INDEX idx_products_featured ON products (is_featured) WHERE deleted_at IS NULL AND is_active = TRUE;
CREATE INDEX idx_products_price ON products (price) WHERE deleted_at IS NULL;
CREATE INDEX idx_products_stock ON products (stock_quantity) WHERE deleted_at IS NULL;
CREATE INDEX idx_products_tags ON products USING GIN (tags);
CREATE INDEX idx_products_search ON products USING GIN (
    to_tsvector('english', COALESCE(name, '') || ' ' || COALESCE(description, '') || ' ' || COALESCE(short_description, ''))
) WHERE deleted_at IS NULL;

-- Constraints
ALTER TABLE products ADD CONSTRAINT ck_products_price_positive CHECK (price >= 0);
ALTER TABLE products ADD CONSTRAINT ck_products_original_price_positive CHECK (original_price >= 0);
ALTER TABLE products ADD CONSTRAINT ck_products_cost_price_positive CHECK (cost_price IS NULL OR cost_price >= 0);
ALTER TABLE products ADD CONSTRAINT ck_products_stock_non_negative CHECK (stock_quantity >= 0);
ALTER TABLE products ADD CONSTRAINT ck_products_min_stock_non_negative CHECK (min_stock_level >= 0);
ALTER TABLE products ADD CONSTRAINT ck_products_tax_rate_valid CHECK (tax_rate >= 0 AND tax_rate <= 100);
```

### 4.9 Product Images
```sql
CREATE TABLE product_images (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    url VARCHAR(500) NOT NULL,
    alt_text VARCHAR(255),
    display_order INTEGER NOT NULL DEFAULT 0,
    is_primary BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_product_images_product ON product_images (product_id);
CREATE UNIQUE INDEX uq_product_images_primary ON product_images (product_id) WHERE is_primary = TRUE;
```

### 4.10 Product Specifications
```sql
CREATE TABLE product_specifications (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    name VARCHAR(100) NOT NULL,
    value VARCHAR(500) NOT NULL,
    display_order INTEGER NOT NULL DEFAULT 0,
    is_filterable BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_product_specifications_product ON product_specifications (product_id);
CREATE UNIQUE INDEX uq_product_specifications_name ON product_specifications (product_id, name);
```

### 4.11 Product Compatibilities
```sql
CREATE TABLE product_compatibilities (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    bike_brand_id UUID NOT NULL REFERENCES bike_brands(id) ON DELETE CASCADE,
    bike_model_id UUID NOT NULL REFERENCES bike_models(id) ON DELETE CASCADE,
    bike_year_id UUID NOT NULL REFERENCES bike_years(id) ON DELETE CASCADE,
    bike_variant_id UUID REFERENCES bike_variants(id) ON DELETE CASCADE,
    year_from INTEGER,  -- For range compatibility
    year_to INTEGER,
    compatibility compatibility_status NOT NULL DEFAULT 'unverified',
    notes TEXT,
    verified_by UUID REFERENCES users(id) ON DELETE SET NULL,
    verified_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_product_compatibilities_product ON product_compatibilities (product_id);
CREATE INDEX idx_product_compatibilities_bike ON product_compatibilities (bike_brand_id, bike_model_id, bike_year_id, bike_variant_id);
CREATE UNIQUE INDEX uq_product_compatibilities_unique ON product_compatibilities (product_id, bike_brand_id, bike_model_id, bike_year_id, bike_variant_id);
```

---

## 5. Inventory Tables

### 5.1 Inventory
```sql
CREATE TABLE inventory (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    warehouse_id UUID REFERENCES warehouses(id) ON DELETE SET NULL,  -- Optional multi-warehouse
    available_quantity INTEGER NOT NULL DEFAULT 0,
    reserved_quantity INTEGER NOT NULL DEFAULT 0,
    damaged_quantity INTEGER NOT NULL DEFAULT 0,
    returned_quantity INTEGER NOT NULL DEFAULT 0,  -- Awaiting inspection
    last_stock_take_at TIMESTAMPTZ,
    last_restocked_at TIMESTAMPTZ,
    reorder_point INTEGER NOT NULL DEFAULT 10,
    reorder_quantity INTEGER NOT NULL DEFAULT 50,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX uq_inventory_product_warehouse ON inventory (product_id, warehouse_id);
CREATE INDEX idx_inventory_low_stock ON inventory (available_quantity) WHERE available_quantity <= reorder_point;

-- Constraints
ALTER TABLE inventory ADD CONSTRAINT ck_inventory_available_non_negative CHECK (available_quantity >= 0);
ALTER TABLE inventory ADD CONSTRAINT ck_inventory_reserved_non_negative CHECK (reserved_quantity >= 0);
ALTER TABLE inventory ADD CONSTRAINT ck_inventory_damaged_non_negative CHECK (damaged_quantity >= 0);
ALTER TABLE inventory ADD CONSTRAINT ck_inventory_returned_non_negative CHECK (returned_quantity >= 0);
```

### 5.2 Inventory Transactions (Audit Trail)
```sql
CREATE TABLE inventory_transactions (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
    warehouse_id UUID REFERENCES warehouses(id) ON DELETE SET NULL,
    type inventory_transaction_type NOT NULL,
    quantity_change INTEGER NOT NULL,  -- Positive for in, negative for out
    quantity_before INTEGER NOT NULL,
    quantity_after INTEGER NOT NULL,
    reference_type VARCHAR(50),  -- order, return, adjustment, purchase, etc.
    reference_id UUID,  -- ID of the reference entity
    batch_number VARCHAR(50),
    expiry_date DATE,
    unit_cost DECIMAL(12,2),
    notes TEXT,
    performed_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_inventory_transactions_product ON inventory_transactions (product_id, created_at DESC);
CREATE INDEX idx_inventory_transactions_reference ON inventory_transactions (reference_type, reference_id);
CREATE INDEX idx_inventory_transactions_type ON inventory_transactions (type, created_at DESC);
CREATE INDEX idx_inventory_transactions_warehouse ON inventory_transactions (warehouse_id, created_at DESC);
```

### 5.3 Inventory Reservations
```sql
CREATE TABLE inventory_reservations (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    warehouse_id UUID REFERENCES warehouses(id) ON DELETE SET NULL,
    quantity INTEGER NOT NULL,
    reference_type VARCHAR(50) NOT NULL,  -- order, cart
    reference_id UUID NOT NULL,  -- order_id or cart_id
    expires_at TIMESTAMPTZ NOT NULL,
    fulfilled_at TIMESTAMPTZ,
    released_at TIMESTAMPTZ,
    release_reason VARCHAR(100),  -- expired, cancelled, fulfilled
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_inventory_reservations_product ON inventory_reservations (product_id) WHERE fulfilled_at IS NULL AND released_at IS NULL;
CREATE INDEX idx_inventory_reservations_reference ON inventory_reservations (reference_type, reference_id);
CREATE INDEX idx_inventory_reservations_expires ON inventory_reservations (expires_at) WHERE fulfilled_at IS NULL AND released_at IS NULL;
```

---

## 6. Cart & Wishlist Tables

### 6.1 Carts
```sql
CREATE TABLE carts (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID REFERENCES users(id) ON DELETE CASCADE,
    session_id VARCHAR(100),  -- For anonymous carts
    coupon_id UUID REFERENCES coupons(id) ON DELETE SET NULL,
    expires_at TIMESTAMPTZ NOT NULL DEFAULT (NOW() + INTERVAL '30 days'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_carts_user ON carts (user_id) WHERE user_id IS NOT NULL;
CREATE INDEX idx_carts_session ON carts (session_id) WHERE session_id IS NOT NULL;
CREATE INDEX idx_carts_expires ON carts (expires_at);
```

### 6.2 Cart Items
```sql
CREATE TABLE cart_items (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    cart_id UUID NOT NULL REFERENCES carts(id) ON DELETE CASCADE,
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    quantity INTEGER NOT NULL DEFAULT 1,
    price_at_add DECIMAL(12,2) NOT NULL,
    selected_variant_id UUID,  -- For future product variants
    added_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX uq_cart_items_cart_product ON cart_items (cart_id, product_id);
CREATE INDEX idx_cart_items_product ON cart_items (product_id);
```

### 6.3 Wishlists
```sql
CREATE TABLE wishlists (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX uq_wishlists_user ON wishlists (user_id);
```

### 6.4 Wishlist Items
```sql
CREATE TABLE wishlist_items (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    wishlist_id UUID NOT NULL REFERENCES wishlists(id) ON DELETE CASCADE,
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    added_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX uq_wishlist_items_wishlist_product ON wishlist_items (wishlist_id, product_id);
CREATE INDEX idx_wishlist_items_product ON wishlist_items (product_id);
```

---

## 7. Coupons

### 7.1 Coupons
```sql
CREATE TABLE coupons (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    code VARCHAR(50) NOT NULL,
    description TEXT,
    type coupon_type NOT NULL,
    value DECIMAL(12,2) NOT NULL,  -- Percentage (0-100) or fixed amount
    min_order_amount DECIMAL(12,2) NOT NULL DEFAULT 0,
    max_discount_amount DECIMAL(12,2),
    valid_from TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    valid_until TIMESTAMPTZ NOT NULL,
    usage_limit INTEGER,  -- NULL = unlimited
    used_count INTEGER NOT NULL DEFAULT 0,
    per_user_limit INTEGER NOT NULL DEFAULT 1,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    applicable_categories UUID[],  -- NULL = all categories
    applicable_brands UUID[],  -- NULL = all brands
    applicable_products UUID[],  -- NULL = all products
    excluded_categories UUID[],
    excluded_brands UUID[],
    excluded_products UUID[],
    new_users_only BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE UNIQUE INDEX uq_coupons_code ON coupons (code) WHERE deleted_at IS NULL;
CREATE INDEX idx_coupons_active ON coupons (is_active, valid_from, valid_until) WHERE deleted_at IS NULL;

-- Constraints
ALTER TABLE coupons ADD CONSTRAINT ck_coupons_percentage CHECK (
    (type = 'percentage' AND value > 0 AND value <= 100) OR
    (type = 'fixed' AND value > 0)
);
ALTER TABLE coupons ADD CONSTRAINT ck_coupons_valid_dates CHECK (valid_until > valid_from);
ALTER TABLE coupons ADD CONSTRAINT ck_coupons_usage_limit CHECK (usage_limit IS NULL OR usage_limit > 0);
```

### 7.2 Coupon Usages
```sql
CREATE TABLE coupon_usages (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    coupon_id UUID NOT NULL REFERENCES coupons(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    order_id UUID REFERENCES orders(id) ON DELETE SET NULL,
    discount_amount DECIMAL(12,2) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_coupon_usages_coupon ON coupon_usages (coupon_id);
CREATE INDEX idx_coupon_usages_user ON coupon_usages (user_id);
CREATE UNIQUE INDEX uq_coupon_usages_coupon_user_order ON coupon_usages (coupon_id, user_id, order_id);
```

---

## 8. Order Tables

### 8.1 Orders
```sql
CREATE TABLE orders (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    order_number VARCHAR(30) NOT NULL,  -- ORD-2026-1001
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    status order_status NOT NULL DEFAULT 'pending',
    payment_method payment_method NOT NULL,
    payment_status payment_status NOT NULL DEFAULT 'pending',
    subtotal DECIMAL(12,2) NOT NULL,
    discount_amount DECIMAL(12,2) NOT NULL DEFAULT 0,
    shipping_amount DECIMAL(12,2) NOT NULL DEFAULT 0,
    tax_amount DECIMAL(12,2) NOT NULL DEFAULT 0,
    total_amount DECIMAL(12,2) NOT NULL,
    currency VARCHAR(3) NOT NULL DEFAULT 'INR',
    coupon_id UUID REFERENCES coupons(id) ON DELETE SET NULL,
    coupon_code VARCHAR(50),
    coupon_discount DECIMAL(12,2) NOT NULL DEFAULT 0,
    delivery_method VARCHAR(50),  -- standard, express
    estimated_delivery_date DATE,
    actual_delivery_date TIMESTAMPTZ,
    cancellation_reason VARCHAR(100),
    cancellation_detail TEXT,
    cancelled_at TIMESTAMPTZ,
    cancelled_by UUID REFERENCES users(id) ON DELETE SET NULL,
    notes TEXT,
    idempotency_key VARCHAR(100) UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE UNIQUE INDEX uq_orders_order_number ON orders (order_number) WHERE deleted_at IS NULL;
CREATE UNIQUE INDEX uq_orders_idempotency_key ON orders (idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE INDEX idx_orders_user ON orders (user_id, created_at DESC) WHERE deleted_at IS NULL;
CREATE INDEX idx_orders_status ON orders (status, created_at DESC) WHERE deleted_at IS NULL;
CREATE INDEX idx_orders_payment_status ON orders (payment_status) WHERE deleted_at IS NULL;
CREATE INDEX idx_orders_date_range ON orders (created_at DESC) WHERE deleted_at IS NULL;
CREATE INDEX idx_orders_delivery_date ON orders (estimated_delivery_date) WHERE deleted_at IS NULL;
```

### 8.2 Order Items
```sql
CREATE TABLE order_items (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    order_id UUID NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
    product_name VARCHAR(255) NOT NULL,
    product_sku VARCHAR(50) NOT NULL,
    product_image_url VARCHAR(500),
    brand_name VARCHAR(100) NOT NULL,
    category_name VARCHAR(100) NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 1,
    unit_price DECIMAL(12,2) NOT NULL,  -- Price at time of order
    original_price DECIMAL(12,2) NOT NULL,  -- MRP at time of order
    discount_percentage DECIMAL(5,2) NOT NULL DEFAULT 0,
    tax_rate DECIMAL(5,2) NOT NULL DEFAULT 18.00,
    total_price DECIMAL(12,2) NOT NULL,  -- quantity * unit_price
    is_returned BOOLEAN NOT NULL DEFAULT FALSE,
    returned_quantity INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_order_items_order ON order_items (order_id);
CREATE INDEX idx_order_items_product ON order_items (product_id);
```

### 8.3 Order Addresses (Snapshots)
```sql
CREATE TABLE order_addresses (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    order_id UUID NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    type VARCHAR(20) NOT NULL,  -- shipping, billing
    name VARCHAR(100) NOT NULL,
    phone VARCHAR(20) NOT NULL,
    address_line_1 VARCHAR(255) NOT NULL,
    address_line_2 VARCHAR(255),
    landmark VARCHAR(100),
    city VARCHAR(100) NOT NULL,
    district VARCHAR(100),
    state VARCHAR(100) NOT NULL,
    country VARCHAR(100) NOT NULL DEFAULT 'India',
    pincode VARCHAR(10) NOT NULL,
    latitude DECIMAL(10,8),
    longitude DECIMAL(11,8),
    delivery_instructions TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_order_addresses_order ON order_addresses (order_id);
```

### 8.4 Order Status History (Timeline)
```sql
CREATE TABLE order_status_history (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    order_id UUID NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    status order_status NOT NULL,
    title VARCHAR(200) NOT NULL,
    description TEXT,
    metadata JSONB,  -- Additional context (tracking_number, delivery_person_id, etc.)
    performed_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_order_status_history_order ON order_status_history (order_id, created_at);
```

---

## 9. Payment Tables

### 9.1 Payments
```sql
CREATE TABLE payments (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    order_id UUID NOT NULL REFERENCES orders(id) ON DELETE RESTRICT,
    payment_method payment_method NOT NULL,
    status payment_status NOT NULL DEFAULT 'pending',
    amount DECIMAL(12,2) NOT NULL,
    currency VARCHAR(3) NOT NULL DEFAULT 'INR',
    transaction_id VARCHAR(100),  -- External gateway transaction ID
    gateway_response JSONB,
    paid_at TIMESTAMPTZ,
    failed_at TIMESTAMPTZ,
    failure_reason VARCHAR(255),
    refunded_amount DECIMAL(12,2) NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_payments_order ON payments (order_id);
CREATE INDEX idx_payments_status ON payments (status);
CREATE INDEX idx_payments_transaction ON payments (transaction_id) WHERE transaction_id IS NOT NULL;
```

### 9.2 Payment Transactions (Detailed Log)
```sql
CREATE TABLE payment_transactions (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    payment_id UUID NOT NULL REFERENCES payments(id) ON DELETE CASCADE,
    type VARCHAR(50) NOT NULL,  -- authorization, capture, refund, void, cod_collection
    amount DECIMAL(12,2) NOT NULL,
    status VARCHAR(50) NOT NULL,  -- success, failed, pending
    gateway_reference VARCHAR(100),
    gateway_response JSONB,
    processed_by UUID REFERENCES users(id) ON DELETE SET NULL,  -- For COD collection
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_payment_transactions_payment ON payment_transactions (payment_id, created_at);
```

---

## 10. Delivery Tables

### 10.1 Delivery Assignments
```sql
CREATE TABLE delivery_assignments (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    order_id UUID NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    delivery_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    assigned_by UUID REFERENCES users(id) ON DELETE SET NULL,
    assigned_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    acknowledged_at TIMESTAMPTZ,
    status VARCHAR(50) NOT NULL DEFAULT 'assigned',  -- assigned, acknowledged, picked_up, out_for_delivery, delivered, failed, returned
    pickup_warehouse_id UUID REFERENCES warehouses(id) ON DELETE SET NULL,
    pickup_confirmed_at TIMESTAMPTZ,
    out_for_delivery_at TIMESTAMPTZ,
    delivered_at TIMESTAMPTZ,
    failed_at TIMESTAMPTZ,
    failure_reason delivery_failure_reason,
    failure_detail TEXT,
    rescheduled_at TIMESTAMPTZ,
    rescheduled_date DATE,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_delivery_assignments_order ON delivery_assignments (order_id);
CREATE INDEX idx_delivery_assignments_delivery_user ON delivery_assignments (delivery_user_id, status);
CREATE INDEX idx_delivery_assignments_status ON delivery_assignments (status);
```

### 10.2 Delivery Attempts
```sql
CREATE TABLE delivery_attempts (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    assignment_id UUID NOT NULL REFERENCES delivery_assignments(id) ON DELETE CASCADE,
    attempt_number INTEGER NOT NULL DEFAULT 1,
    attempted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    status VARCHAR(50) NOT NULL,  -- success, failed
    failure_reason delivery_failure_reason,
    failure_detail TEXT,
    customer_contacted BOOLEAN NOT NULL DEFAULT FALSE,
    contact_method VARCHAR(50),  -- phone, doorbell, app_notification
    latitude DECIMAL(10,8),
    longitude DECIMAL(11,8),
    notes TEXT
);

CREATE INDEX idx_delivery_attempts_assignment ON delivery_attempts (assignment_id, attempt_number);
```

### 10.3 Delivery OTPs
```sql
CREATE TABLE delivery_otps (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    assignment_id UUID NOT NULL REFERENCES delivery_assignments(id) ON DELETE CASCADE,
    otp_hash VARCHAR(255) NOT NULL,  -- Argon2 hash
    sent_to_phone VARCHAR(20) NOT NULL,
    sent_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    verified_at TIMESTAMPTZ,
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3
);

CREATE INDEX idx_delivery_otps_assignment ON delivery_otps (assignment_id) WHERE verified_at IS NULL;
CREATE INDEX idx_delivery_otps_expires ON delivery_otps (expires_at) WHERE verified_at IS NULL;
```

### 10.4 Delivery Proofs
```sql
CREATE TABLE delivery_proofs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    assignment_id UUID NOT NULL REFERENCES delivery_assignments(id) ON DELETE CASCADE,
    proof_type VARCHAR(50) NOT NULL,  -- photo, signature, otp_verification
    file_url VARCHAR(500) NOT NULL,
    file_type VARCHAR(50),
    file_size INTEGER,
    latitude DECIMAL(10,8),
    longitude DECIMAL(11,8),
    captured_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    uploaded_by UUID REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX idx_delivery_proofs_assignment ON delivery_proofs (assignment_id);
```

### 10.5 Cash Settlements
```sql
CREATE TABLE cash_settlements (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    delivery_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    settlement_number VARCHAR(30) NOT NULL UNIQUE,  -- SET-2026-001
    period_start DATE NOT NULL,
    period_end DATE NOT NULL,
    total_collected DECIMAL(12,2) NOT NULL DEFAULT 0,
    total_refunded DECIMAL(12,2) NOT NULL DEFAULT 0,
    net_amount DECIMAL(12,2) NOT NULL DEFAULT 0,
    status VARCHAR(50) NOT NULL DEFAULT 'pending',  -- pending, verified, paid, disputed
    verified_by UUID REFERENCES users(id) ON DELETE SET NULL,
    verified_at TIMESTAMPTZ,
    paid_at TIMESTAMPTZ,
    payment_reference VARCHAR(100),
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_cash_settlements_delivery_user ON cash_settlements (delivery_user_id, period_start DESC);
CREATE INDEX idx_cash_settlements_status ON cash_settlements (status);
```

### 10.6 Cash Settlement Items
```sql
CREATE TABLE cash_settlement_items (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    settlement_id UUID NOT NULL REFERENCES cash_settlements(id) ON DELETE CASCADE,
    order_id UUID NOT NULL REFERENCES orders(id) ON DELETE RESTRICT,
    assignment_id UUID NOT NULL REFERENCES delivery_assignments(id) ON DELETE RESTRICT,
    collected_amount DECIMAL(12,2) NOT NULL,
    refunded_amount DECIMAL(12,2) NOT NULL DEFAULT 0,
    net_amount DECIMAL(12,2) NOT NULL,
    collected_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_cash_settlement_items_settlement ON cash_settlement_items (settlement_id);
```

---

## 11. Returns & Refunds Tables

### 11.1 Returns
```sql
CREATE TABLE returns (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    return_number VARCHAR(30) NOT NULL UNIQUE,  -- RET-2026-001
    order_id UUID NOT NULL REFERENCES orders(id) ON DELETE RESTRICT,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    status return_status NOT NULL DEFAULT 'requested',
    reason return_reason NOT NULL,
    reason_detail TEXT,
    images TEXT[],  -- Array of image URLs
    preferred_pickup_date DATE,
    pickup_address_id UUID REFERENCES addresses(id) ON DELETE SET NULL,
    pickup_scheduled_at TIMESTAMPTZ,
    picked_up_at TIMESTAMPTZ,
    inspection_notes TEXT,
    inspected_by UUID REFERENCES users(id) ON DELETE SET NULL,
    inspected_at TIMESTAMPTZ,
    approved_by UUID REFERENCES users(id) ON DELETE SET NULL,
    approved_at TIMESTAMPTZ,
    rejected_by UUID REFERENCES users(id) ON DELETE SET NULL,
    rejected_at TIMESTAMPTZ,
    rejection_reason VARCHAR(255),
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_returns_order ON returns (order_id);
CREATE INDEX idx_returns_user ON returns (user_id, created_at DESC);
CREATE INDEX idx_returns_status ON returns (status);
```

### 11.2 Return Items
```sql
CREATE TABLE return_items (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    return_id UUID NOT NULL REFERENCES returns(id) ON DELETE CASCADE,
    order_item_id UUID NOT NULL REFERENCES order_items(id) ON DELETE RESTRICT,
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
    quantity INTEGER NOT NULL DEFAULT 1,
    reason return_reason NOT NULL,
    reason_detail TEXT,
    condition_on_receipt VARCHAR(50),  -- new, used, damaged, missing_parts
    refund_amount DECIMAL(12,2) NOT NULL DEFAULT 0,
    restock_eligible BOOLEAN NOT NULL DEFAULT FALSE,
    restocked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_return_items_return ON return_items (return_id);
CREATE INDEX idx_return_items_order_item ON return_items (order_item_id);
```

### 11.3 Refunds
```sql
CREATE TABLE refunds (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    refund_number VARCHAR(30) NOT NULL UNIQUE,  -- REF-2026-001
    return_id UUID NOT NULL REFERENCES returns(id) ON DELETE RESTRICT,
    order_id UUID NOT NULL REFERENCES orders(id) ON DELETE RESTRICT,
    payment_id UUID REFERENCES payments(id) ON DELETE SET NULL,
    status refund_status NOT NULL DEFAULT 'pending',
    amount DECIMAL(12,2) NOT NULL,
    currency VARCHAR(3) NOT NULL DEFAULT 'INR',
    method VARCHAR(50),  -- original_payment, wallet, bank_transfer
    processed_by UUID REFERENCES users(id) ON DELETE SET NULL,
    processed_at TIMESTAMPTZ,
    gateway_reference VARCHAR(100),
    gateway_response JSONB,
    failure_reason VARCHAR(255),
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_refunds_return ON refunds (return_id);
CREATE INDEX idx_refunds_order ON refunds (order_id);
CREATE INDEX idx_refunds_status ON refunds (status);
```

---

## 12. Reviews Tables

### 12.1 Reviews
```sql
CREATE TABLE reviews (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    order_id UUID NOT NULL REFERENCES orders(id) ON DELETE RESTRICT,
    order_item_id UUID NOT NULL REFERENCES order_items(id) ON DELETE RESTRICT,
    rating INTEGER NOT NULL,  -- 1-5
    title VARCHAR(200),
    comment TEXT,
    is_verified_purchase BOOLEAN NOT NULL DEFAULT TRUE,
    is_approved BOOLEAN NOT NULL DEFAULT FALSE,  -- Admin moderation
    approved_by UUID REFERENCES users(id) ON DELETE SET NULL,
    approved_at TIMESTAMPTZ,
    helpful_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE UNIQUE INDEX uq_reviews_order_item ON reviews (order_item_id) WHERE deleted_at IS NULL;
CREATE INDEX idx_reviews_product ON reviews (product_id, is_approved, created_at DESC) WHERE deleted_at IS NULL;
CREATE INDEX idx_reviews_user ON reviews (user_id, created_at DESC) WHERE deleted_at IS NULL;
CREATE INDEX idx_reviews_rating ON reviews (rating) WHERE deleted_at IS NULL;

-- Constraints
ALTER TABLE reviews ADD CONSTRAINT ck_reviews_rating CHECK (rating BETWEEN 1 AND 5);
```

### 12.2 Review Images
```sql
CREATE TABLE review_images (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    review_id UUID NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    url VARCHAR(500) NOT NULL,
    display_order INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_review_images_review ON review_images (review_id);
```

---

## 13. Content & Settings Tables

### 13.1 Banners
```sql
CREATE TABLE banners (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    title VARCHAR(200),
    subtitle TEXT,
    image_url VARCHAR(500) NOT NULL,
    mobile_image_url VARCHAR(500),
    link_url VARCHAR(500),
    link_text VARCHAR(100),
    position banner_position NOT NULL DEFAULT 'home_hero',
    display_order INTEGER NOT NULL DEFAULT 0,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    valid_from TIMESTAMPTZ,
    valid_until TIMESTAMPTZ,
    target_audience VARCHAR(50),  -- all, new_users, returning_users
    background_color VARCHAR(7),  -- Hex color
    text_color VARCHAR(7),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE INDEX idx_banners_position_active ON banners (position, is_active, valid_from, valid_until) WHERE deleted_at IS NULL;
```

### 13.2 Notifications
```sql
CREATE TABLE notifications (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    type notification_type NOT NULL,
    title VARCHAR(200) NOT NULL,
    message TEXT NOT NULL,
    link_url VARCHAR(500),
    image_url VARCHAR(500),
    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    read_at TIMESTAMPTZ,
    metadata JSONB,  -- Additional context (order_id, product_id, etc.)
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_notifications_user ON notifications (user_id, is_read, created_at DESC);
CREATE INDEX idx_notifications_type ON notifications (type, created_at DESC);
```

### 13.3 Email Logs
```sql
CREATE TABLE email_logs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    to_email VARCHAR(255) NOT NULL,
    to_name VARCHAR(100),
    template_name VARCHAR(100) NOT NULL,
    subject VARCHAR(500) NOT NULL,
    status VARCHAR(50) NOT NULL,  -- sent, failed, bounced, queued
    error_message TEXT,
    metadata JSONB,  -- Template variables used
    sent_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_email_logs_email ON email_logs (to_email, created_at DESC);
CREATE INDEX idx_email_logs_status ON email_logs (status, created_at DESC);
CREATE INDEX idx_email_logs_template ON email_logs (template_name, created_at DESC);
```

### 13.4 Shipping Zones
```sql
CREATE TABLE shipping_zones (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(100) NOT NULL,
    description TEXT,
    states TEXT[],  -- Array of state names
    cities TEXT[],  -- Array of city names
    pincodes TEXT[],  -- Array of PIN codes or prefixes
    base_shipping_cost DECIMAL(10,2) NOT NULL DEFAULT 99.00,
    free_shipping_threshold DECIMAL(12,2) NOT NULL DEFAULT 1999.00,
    express_shipping_cost DECIMAL(10,2) NOT NULL DEFAULT 149.00,
    express_free_threshold DECIMAL(12,2),
    estimated_days_min INTEGER NOT NULL DEFAULT 3,
    estimated_days_max INTEGER NOT NULL DEFAULT 5,
    cod_available BOOLEAN NOT NULL DEFAULT TRUE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    priority INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_shipping_zones_active ON shipping_zones (is_active, priority);
```

### 13.5 Serviceable Postcodes
```sql
CREATE TABLE serviceable_postcodes (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    pincode VARCHAR(10) NOT NULL,
    city VARCHAR(100) NOT NULL,
    state VARCHAR(100) NOT NULL,
    shipping_zone_id UUID REFERENCES shipping_zones(id) ON DELETE SET NULL,
    is_serviceable BOOLEAN NOT NULL DEFAULT TRUE,
    delivery_days_min INTEGER NOT NULL DEFAULT 2,
    delivery_days_max INTEGER NOT NULL DEFAULT 5,
    cod_available BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX uq_serviceable_postcodes_pincode ON serviceable_postcodes (pincode);
CREATE INDEX idx_serviceable_postcodes_zone ON serviceable_postcodes (shipping_zone_id);
CREATE INDEX idx_serviceable_postcodes_serviceable ON serviceable_postcodes (is_serviceable);
```

### 13.6 Tax Settings
```sql
CREATE TABLE tax_settings (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(100) NOT NULL,  -- GST, VAT, etc.
    rate DECIMAL(5,2) NOT NULL,
    hsn_code VARCHAR(20),
    description TEXT,
    is_default BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    valid_from DATE NOT NULL DEFAULT CURRENT_DATE,
    valid_until DATE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX uq_tax_settings_default ON tax_settings (is_default) WHERE is_default = TRUE;
```

### 13.7 Store Settings
```sql
CREATE TABLE store_settings (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    key VARCHAR(100) NOT NULL UNIQUE,
    value JSONB NOT NULL,
    description TEXT,
    is_public BOOLEAN NOT NULL DEFAULT FALSE,  -- Exposed to frontend
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Example keys:
-- general: {store_name, store_email, store_phone, store_address, currency, timezone}
-- business: {gstin, pan, cin, registration_number}
-- invoice: {prefix, series_start, terms_conditions, footer_note}
-- shipping: {default_zone, free_shipping_threshold, cod_charges}
-- seo: {site_title, site_description, og_image, twitter_handle}
-- features: {guest_checkout, wishlist, reviews, compare, loyalty_points}
```

### 13.8 Business Information
```sql
CREATE TABLE business_info (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    key VARCHAR(100) NOT NULL UNIQUE,
    value JSONB NOT NULL,
    description TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

---

## 14. Audit & System Tables

### 14.1 Audit Logs
```sql
CREATE TABLE audit_logs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    action VARCHAR(100) NOT NULL,  -- create, update, delete, login, logout, etc.
    resource_type VARCHAR(100) NOT NULL,  -- order, product, user, etc.
    resource_id UUID,
    old_values JSONB,
    new_values JSONB,
    ip_address INET,
    user_agent TEXT,
    request_id VARCHAR(100),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_audit_logs_user ON audit_logs (user_id, created_at DESC);
CREATE INDEX idx_audit_logs_resource ON audit_logs (resource_type, resource_id, created_at DESC);
CREATE INDEX idx_audit_logs_action ON audit_logs (action, created_at DESC);
CREATE INDEX idx_audit_logs_request ON audit_logs (request_id);
```

### 14.2 Idempotency Keys
```sql
CREATE TABLE idempotency_keys (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    key VARCHAR(100) NOT NULL UNIQUE,
    user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    request_method VARCHAR(10) NOT NULL,
    request_path VARCHAR(500) NOT NULL,
    request_body JSONB,
    response_status INTEGER,
    response_body JSONB,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_idempotency_keys_user ON idempotency_keys (user_id, created_at DESC);
CREATE INDEX idx_idempotency_keys_expires ON idempotency_keys (expires_at);
```

### 14.3 Outbox Events (For Reliable Messaging)
```sql
CREATE TABLE outbox_events (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    event_type VARCHAR(100) NOT NULL,  -- order.created, payment.confirmed, etc.
    aggregate_type VARCHAR(100) NOT NULL,  -- order, payment, user, etc.
    aggregate_id UUID NOT NULL,
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    processed_at TIMESTAMPTZ,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT
);

CREATE INDEX idx_outbox_events_unprocessed ON outbox_events (created_at) WHERE processed_at IS NULL;
CREATE INDEX idx_outbox_events_aggregate ON outbox_events (aggregate_type, aggregate_id);
```

---

## 15. Supporting Tables

### 15.1 Warehouses (For Multi-location Inventory)
```sql
CREATE TABLE warehouses (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    code VARCHAR(20) NOT NULL UNIQUE,
    name VARCHAR(100) NOT NULL,
    address_line_1 VARCHAR(255) NOT NULL,
    address_line_2 VARCHAR(255),
    city VARCHAR(100) NOT NULL,
    state VARCHAR(100) NOT NULL,
    country VARCHAR(100) NOT NULL DEFAULT 'India',
    pincode VARCHAR(10) NOT NULL,
    latitude DECIMAL(10,8),
    longitude DECIMAL(11,8),
    manager_name VARCHAR(100),
    manager_phone VARCHAR(20),
    manager_email VARCHAR(255),
    capacity_sqft INTEGER,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    is_default BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE UNIQUE INDEX uq_warehouses_default ON warehouses (is_default) WHERE is_default = TRUE AND deleted_at IS NULL;
```

### 15.2 Suppliers
```sql
CREATE TABLE suppliers (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(200) NOT NULL,
    code VARCHAR(50) UNIQUE,
    contact_person VARCHAR(100),
    email VARCHAR(255),
    phone VARCHAR(20),
    address_line_1 VARCHAR(255),
    address_line_2 VARCHAR(255),
    city VARCHAR(100),
    state VARCHAR(100),
    country VARCHAR(100) DEFAULT 'India',
    pincode VARCHAR(10),
    gstin VARCHAR(15),
    pan VARCHAR(10),
    payment_terms VARCHAR(100),  -- Net 30, Net 45, etc.
    lead_time_days INTEGER NOT NULL DEFAULT 7,
    categories UUID[],  -- Category IDs they supply
    rating DECIMAL(3,2) DEFAULT 5.00,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    is_preferred BOOLEAN NOT NULL DEFAULT FALSE,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE INDEX idx_suppliers_active ON suppliers (is_active) WHERE deleted_at IS NULL;
```

---

## 16. Database Functions & Triggers

### 16.1 Updated At Trigger
```sql
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Apply to all tables with updated_at
CREATE TRIGGER update_users_updated_at BEFORE UPDATE ON users FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
CREATE TRIGGER update_customer_profiles_updated_at BEFORE UPDATE ON customer_profiles FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
-- ... repeat for all tables with updated_at
```

### 16.2 Order Number Generation
```sql
CREATE OR REPLACE FUNCTION generate_order_number()
RETURNS VARCHAR(30) AS $$
DECLARE
    year_part VARCHAR(4) := TO_CHAR(NOW(), 'YYYY');
    seq_num INTEGER;
    order_num VARCHAR(30);
BEGIN
    SELECT COALESCE(MAX(CAST(SPLIT_PART(order_number, '-', 3) AS INTEGER)), 0) + 1
    INTO seq_num
    FROM orders
    WHERE order_number LIKE 'ORD-' || year_part || '-%';
    
    order_num := 'ORD-' || year_part || '-' || LPAD(seq_num::TEXT, 4, '0');
    RETURN order_num;
END;
$$ LANGUAGE plpgsql;
```

### 16.3 Return Number Generation
```sql
CREATE OR REPLACE FUNCTION generate_return_number()
RETURNS VARCHAR(30) AS $$
DECLARE
    year_part VARCHAR(4) := TO_CHAR(NOW(), 'YYYY');
    seq_num INTEGER;
    return_num VARCHAR(30);
BEGIN
    SELECT COALESCE(MAX(CAST(SPLIT_PART(return_number, '-', 2) AS INTEGER)), 0) + 1
    INTO seq_num
    FROM returns
    WHERE return_number LIKE 'RET-' || year_part || '-%';
    
    return_num := 'RET-' || year_part || '-' || LPAD(seq_num::TEXT, 4, '0');
    RETURN return_num;
END;
$$ LANGUAGE plpgsql;
```

### 16.4 Settlement Number Generation
```sql
CREATE OR REPLACE FUNCTION generate_settlement_number()
RETURNS VARCHAR(30) AS $$
DECLARE
    year_part VARCHAR(4) := TO_CHAR(NOW(), 'YYYY');
    seq_num INTEGER;
    settlement_num VARCHAR(30);
BEGIN
    SELECT COALESCE(MAX(CAST(SPLIT_PART(settlement_number, '-', 2) AS INTEGER)), 0) + 1
    INTO seq_num
    FROM cash_settlements
    WHERE settlement_number LIKE 'SET-' || year_part || '-%';
    
    settlement_num := 'SET-' || year_part || '-' || LPAD(seq_num::TEXT, 4, '0');
    RETURN settlement_num;
END;
$$ LANGUAGE plpgsql;
```

### 16.5 Refund Number Generation
```sql
CREATE OR REPLACE FUNCTION generate_refund_number()
RETURNS VARCHAR(30) AS $$
DECLARE
    year_part VARCHAR(4) := TO_CHAR(NOW(), 'YYYY');
    seq_num INTEGER;
    refund_num VARCHAR(30);
BEGIN
    SELECT COALESCE(MAX(CAST(SPLIT_PART(refund_number, '-', 2) AS INTEGER)), 0) + 1
    INTO seq_num
    FROM refunds
    WHERE refund_number LIKE 'REF-' || year_part || '-%';
    
    refund_num := 'REF-' || year_part || '-' || LPAD(seq_num::TEXT, 4, '0');
    RETURN refund_num;
END;
$$ LANGUAGE plpgsql;
```

---

## 17. Row Level Security (RLS) Policies

```sql
-- Enable RLS on sensitive tables
ALTER TABLE customer_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE delivery_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE addresses ENABLE ROW LEVEL SECURITY;
ALTER TABLE orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE order_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE payments ENABLE ROW LEVEL SECURITY;
ALTER TABLE carts ENABLE ROW LEVEL SECURITY;
CREATE POLICY customer_own_data ON customer_profiles FOR ALL USING (user_id = current_user_id());
CREATE POLICY delivery_own_data ON delivery_profiles FOR ALL USING (user_id = current_user_id());
CREATE POLICY address_own_data ON addresses FOR ALL USING (user_id = current_user_id());
CREATE POLICY order_own_data ON orders FOR SELECT USING (user_id = current_user_id());
-- Admin policies bypass RLS
```

---

## 18. Materialized Views (For Reporting)

### 18.1 Daily Sales Summary
```sql
CREATE MATERIALIZED VIEW mv_daily_sales AS
SELECT
    DATE(created_at AT TIME ZONE 'Asia/Kolkata') as sale_date,
    COUNT(*) as total_orders,
    SUM(total_amount) as total_revenue,
    AVG(total_amount) as avg_order_value,
    COUNT(DISTINCT user_id) as unique_customers,
    SUM(CASE WHEN payment_method = 'cod' THEN 1 ELSE 0 END) as cod_orders,
    SUM(CASE WHEN payment_method = 'cod' THEN total_amount ELSE 0 END) as cod_revenue
FROM orders
WHERE deleted_at IS NULL
GROUP BY DATE(created_at AT TIME ZONE 'Asia/Kolkata');

CREATE UNIQUE INDEX uq_mv_daily_sales_date ON mv_daily_sales (sale_date);
```

### 18.2 Product Performance
```sql
CREATE MATERIALIZED VIEW mv_product_performance AS
SELECT
    p.id as product_id,
    p.name,
    p.sku,
    p.brand_id,
    p.category_id,
    COALESCE(SUM(oi.quantity), 0) as total_quantity_sold,
    COALESCE(SUM(oi.total_price), 0) as total_revenue,
    COALESCE(COUNT(DISTINCT oi.order_id), 0) as order_count,
    COALESCE(AVG(r.rating), 0) as avg_rating,
    COALESCE(COUNT(r.id), 0) as review_count
FROM products p
LEFT JOIN order_items oi ON p.id = oi.product_id
LEFT JOIN orders o ON oi.order_id = o.id AND o.deleted_at IS NULL AND o.status NOT IN ('cancelled', 'returned')
LEFT JOIN reviews r ON p.id = r.product_id AND r.deleted_at IS NULL AND r.is_approved = TRUE
WHERE p.deleted_at IS NULL
GROUP BY p.id, p.name, p.sku, p.brand_id, p.category_id;

CREATE UNIQUE INDEX uq_mv_product_performance_id ON mv_product_performance (product_id);
```

---

## 19. Index Summary for Performance

| Table | Key Indexes |
|-------|-------------|
| users | email_normalized (unique), role+status |
| addresses | user_id, pincode, user_id+is_default |
| products | sku (unique), slug (unique), brand_id, category_id, is_active, price, stock, tags (GIN), search (GIN) |
| product_compatibilities | product_id, bike_brand+model+year+variant |
| inventory | product_id+warehouse (unique), available_quantity (for low stock) |
| inventory_transactions | product_id+created_at, reference_type+reference_id |
| carts | user_id, session_id |
| cart_items | cart_id+product_id (unique) |
| wishlists | user_id (unique) |
| wishlist_items | wishlist_id+product_id (unique) |
| coupons | code (unique), is_active+valid_from+valid_until |
| orders | order_number (unique), user_id+created_at, status, idempotency_key |
| order_items | order_id, product_id |
| payments | order_id, status, transaction_id |
| delivery_assignments | order_id, delivery_user_id+status |
| returns | order_id, user_id, status |
| reviews | order_item_id (unique), product_id+is_approved, user_id |
| audit_logs | user_id, resource_type+resource_id, request_id |

---

## 20. Migration Strategy

1. **Initial Migration (V1)**: Core tables - users, roles, auth, addresses, categories, brands, bike hierarchy
2. **Catalog Migration (V2)**: Products, images, specifications, compatibilities
3. **Inventory Migration (V3)**: Inventory, transactions, reservations
4. **Cart/Wishlist Migration (V4)**: Carts, cart items, wishlists, coupons
5. **Order Migration (V5)**: Orders, order items, order addresses, status history
6. **Payment Migration (V6)**: Payments, payment transactions
7. **Delivery Migration (V7)**: Delivery assignments, attempts, OTPs, proofs, settlements
8. **Returns Migration (V8)**: Returns, return items, refunds
9. **Reviews Migration (V9)**: Reviews, review images
10. **Content Migration (V10)**: Banners, notifications, email logs, shipping, taxes, settings
11. **System Migration (V11)**: Audit logs, idempotency keys, outbox events, warehouses, suppliers
12. **RLS & Functions Migration (V12)**: Row level security, triggers, materialized views

---

*This database design supports all frontend requirements with proper normalization, constraints, indexes, and audit trails. All monetary values use DECIMAL(12,2) for precision. UUIDs are used for all primary keys. Soft deletes are implemented where appropriate.*