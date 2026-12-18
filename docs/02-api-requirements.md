# API Requirements Document

## API Specification for MotoParts Backend

**Base Path:** `/api/v1`

**Content-Type:** `application/json`

**Authentication:** Bearer Token (JWT) in Authorization header

---

## 1. Standard Response Formats

### Success Response
```json
{
  "success": true,
  "message": "Operation completed successfully",
  "data": {},
  "meta": {
    "page": 1,
    "limit": 20,
    "total": 100,
    "total_pages": 5
  },
  "request_id": "req_abc123"
}
```

### Error Response
```json
{
  "success": false,
  "message": "Validation failed",
  "error_code": "VALIDATION_ERROR",
  "errors": [
    {
      "field": "email",
      "message": "Invalid email address",
      "code": "INVALID_EMAIL"
    }
  ],
  "request_id": "req_abc123"
}
```

### HTTP Status Codes
- `200` - Success
- `201` - Created
- `204` - No Content
- `400` - Bad Request / Validation Error
- `401` - Unauthorized
- `403` - Forbidden
- `404` - Not Found
- `409` - Conflict
- `422` - Unprocessable Entity
- `429` - Too Many Requests
- `500` - Internal Server Error
- `503` - Service Unavailable

---

## 2. Authentication APIs

### 2.1 Customer Email OTP Authentication

#### Send OTP
```
POST /api/v1/auth/send-otp
```
**Request:**
```json
{
  "email": "customer@example.com",
  "ip_address": "192.168.1.1"  // optional, auto-detected
}
```
**Response (200):**
```json
{
  "success": true,
  "message": "OTP sent to email",
  "data": {
    "challenge_id": "chlg_abc123",
    "expires_in_seconds": 300,
    "resend_after_seconds": 60
  }
}
```

#### Verify OTP
```
POST /api/v1/auth/verify-otp
```
**Request:**
```json
{
  "email": "customer@example.com",
  "otp": "123456",
  "challenge_id": "chlg_abc123"
}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Authentication successful",
  "data": {
    "access_token": "eyJhbGciOi...",
    "refresh_token": "eyJhbGciOi...",
    "token_type": "bearer",
    "expires_in": 900,
    "user": {
      "id": "usr_abc123",
      "email": "customer@example.com",
      "name": "John Doe",
      "phone": "+91 98765 43210",
      "role": "customer",
      "email_verified": true,
      "created_at": "2026-01-15T10:30:00Z"
    },
    "is_new_customer": false
  }
}
```

#### Resend OTP
```
POST /api/v1/auth/resend-otp
```
**Request:**
```json
{
  "email": "customer@example.com",
  "challenge_id": "chlg_abc123"
}
```
**Response (200):**
```json
{
  "success": true,
  "message": "OTP resent",
  "data": {
    "challenge_id": "chlg_abc123",
    "expires_in_seconds": 300,
    "resend_after_seconds": 60
  }
}
```

### 2.2 Admin & Delivery Authentication

#### Admin Login
```
POST /api/v1/auth/admin/login
```
**Request:**
```json
{
  "email": "admin@motoparts.com",
  "password": "secure_password"
}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Admin login successful",
  "data": {
    "access_token": "eyJhbGciOi...",
    "refresh_token": "eyJhbGciOi...",
    "token_type": "bearer",
    "expires_in": 900,
    "user": {
      "id": "usr_admin1",
      "email": "admin@motoparts.com",
      "name": "Admin User",
      "role": "admin",
      "permissions": ["customers.read", "customers.write", "products.*", "orders.*", "..."]
    }
  }
}
```

#### Delivery Login
```
POST /api/v1/auth/delivery/login
```
**Request:**
```json
{
  "email": "delivery@motoparts.com",
  "password": "secure_password"
}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Delivery login successful",
  "data": {
    "access_token": "eyJhbGciOi...",
    "refresh_token": "eyJhbGciOi...",
    "token_type": "bearer",
    "expires_in": 900,
    "user": {
      "id": "usr_del1",
      "email": "delivery@motoparts.com",
      "name": "Delivery Partner",
      "role": "delivery",
      "delivery_profile": {
        "id": "dlv_abc123",
        "employee_id": "DEL001",
        "phone": "+91 98765 43210",
        "vehicle_number": "KA01AB1234",
        "is_active": true
      }
    }
  }
}
```

### 2.3 Token Management

#### Refresh Token
```
POST /api/v1/auth/refresh
```
**Request:**
```json
{
  "refresh_token": "eyJhbGciOi..."
}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Token refreshed",
  "data": {
    "access_token": "eyJhbGciOi...",
    "refresh_token": "eyJhbGciOi...",  // Rotated
    "token_type": "bearer",
    "expires_in": 900
  }
}
```

#### Logout
```
POST /api/v1/auth/logout
```
**Request:**
```json
{
  "refresh_token": "eyJhbGciOi..."
}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Logged out successfully"
}
```

#### Logout All Sessions
```
POST /api/v1/auth/logout-all
```
**Response (200):**
```json
{
  "success": true,
  "message": "All sessions revoked"
}
```

#### Get Current User
```
GET /api/v1/auth/me
```
**Headers:** `Authorization: Bearer <access_token>`
**Response (200):**
```json
{
  "success": true,
  "message": "User profile retrieved",
  "data": {
    "id": "usr_abc123",
    "email": "customer@example.com",
    "name": "John Doe",
    "phone": "+91 98765 43210",
    "role": "customer",
    "email_verified": true,
    "avatar_url": "https://...",
    "created_at": "2026-01-15T10:30:00Z",
    "last_login_at": "2026-12-18T08:00:00Z"
  }
}
```

#### List Sessions
```
GET /api/v1/auth/sessions
```
**Response (200):**
```json
{
  "success": true,
  "message": "Active sessions retrieved",
  "data": [
    {
      "id": "ses_abc123",
      "device_info": "Chrome on Windows",
      "ip_address": "192.168.1.1",
      "created_at": "2026-12-18T08:00:00Z",
      "last_activity_at": "2026-12-18T09:30:00Z",
      "is_current": true
    }
  ]
}
```

#### Revoke Session
```
DELETE /api/v1/auth/sessions/{session_id}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Session revoked"
}
```

### 2.4 Password Management (Admin/Delivery Only)

#### Forgot Password
```
POST /api/v1/auth/forgot-password
```
**Request:**
```json
{
  "email": "admin@motoparts.com",
  "role": "admin"  // or "delivery"
}
```
**Response (200):**
```json
{
  "success": true,
  "message": "If the account exists, a password reset link has been sent"
}
```

#### Reset Password
```
POST /api/v1/auth/reset-password
```
**Request:**
```json
{
  "token": "reset_token_from_email",
  "password": "new_secure_password",
  "confirm_password": "new_secure_password"
}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Password reset successful"
}
```

#### Change Password
```
PATCH /api/v1/auth/change-password
```
**Headers:** `Authorization: Bearer <access_token>`
**Request:**
```json
{
  "current_password": "old_password",
  "new_password": "new_secure_password",
  "confirm_password": "new_secure_password"
}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Password changed successfully"
}
```

---

## 3. Customer Profile APIs

### Get Profile
```
GET /api/v1/customers/me
```
**Response (200):**
```json
{
  "success": true,
  "message": "Profile retrieved",
  "data": {
    "id": "usr_abc123",
    "email": "customer@example.com",
    "name": "John Doe",
    "phone": "+91 98765 43210",
    "avatar_url": "https://...",
    "email_verified": true,
    "created_at": "2026-01-15T10:30:00Z",
    "last_login_at": "2026-12-18T08:00:00Z"
  }
}
```

### Update Profile
```
PATCH /api/v1/customers/me
```
**Request:**
```json
{
  "name": "John Doe",
  "phone": "+91 98765 43210",
  "avatar_url": "https://..."
}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Profile updated",
  "data": { ... }
}
```

---

## 4. Address Management APIs

### List Addresses
```
GET /api/v1/customers/me/addresses
```
**Response (200):**
```json
{
  "success": true,
  "message": "Addresses retrieved",
  "data": [
    {
      "id": "addr_abc123",
      "type": "home",
      "name": "John Doe",
      "phone": "+91 98765 43210",
      "address_line_1": "42, 100 Feet Road",
      "address_line_2": "Near Metro Station",
      "city": "Bengaluru",
      "state": "Karnataka",
      "pincode": "560038",
      "country": "India",
      "latitude": 12.9716,
      "longitude": 77.5946,
      "is_default": true,
      "created_at": "2026-01-15T10:30:00Z"
    }
  ]
}
```

### Create Address
```
POST /api/v1/customers/me/addresses
```
**Request:**
```json
{
  "type": "home",
  "name": "John Doe",
  "phone": "+91 98765 43210",
  "address_line_1": "42, 100 Feet Road",
  "address_line_2": "Near Metro Station",
  "city": "Bengaluru",
  "state": "Karnataka",
  "pincode": "560038",
  "country": "India",
  "latitude": 12.9716,
  "longitude": 77.5946,
  "is_default": true
}
```
**Response (201):**
```json
{
  "success": true,
  "message": "Address created",
  "data": { ... }
}
```

### Update Address
```
PATCH /api/v1/customers/me/addresses/{address_id}
```
**Request:**
```json
{
  "name": "John Doe",
  "phone": "+91 98765 43210",
  "address_line_1": "Updated Address",
  "city": "Bengaluru",
  "state": "Karnataka",
  "pincode": "560038"
}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Address updated",
  "data": { ... }
}
```

### Delete Address
```
DELETE /api/v1/customers/me/addresses/{address_id}
```
**Response (204):** No content

### Set Default Address
```
PATCH /api/v1/customers/me/addresses/{address_id}/default
```
**Response (200):**
```json
{
  "success": true,
  "message": "Default address updated",
  "data": { ... }
}
```

### Validate Serviceability
```
POST /api/v1/addresses/validate-serviceability
```
**Request:**
```json
{
  "pincode": "560038"
}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Serviceability checked",
  "data": {
    "serviceable": true,
    "delivery_days": 2,
    "shipping_cost": 0,
    "cod_available": true
  }
}
```

---

## 5. Bike & Compatibility APIs

### List Bike Brands
```
GET /api/v1/bike-brands
```
**Response (200):**
```json
{
  "success": true,
  "message": "Bike brands retrieved",
  "data": [
    {
      "id": "bb_royal_enfield",
      "name": "Royal Enfield",
      "logo_url": "https://...",
      "models_count": 4
    }
  ]
}
```

### List Models for Brand
```
GET /api/v1/bike-brands/{brand_id}/models
```
**Response (200):**
```json
{
  "success": true,
  "message": "Models retrieved",
  "data": [
    {
      "id": "bm_classic_350",
      "brand_id": "bb_royal_enfield",
      "name": "Classic 350",
      "image_url": "https://...",
      "years_count": 3
    }
  ]
}
```

### List Years for Model
```
GET /api/v1/bike-models/{model_id}/years
```
**Response (200):**
```json
{
  "success": true,
  "message": "Years retrieved",
  "data": [
    {
      "id": "by_2024_classic_350",
      "model_id": "bm_classic_350",
      "year": 2024,
      "variants_count": 2
    }
  ]
}
```

### List Variants for Year
```
GET /api/v1/bike-years/{year_id}/variants
```
**Response (200):**
```json
{
  "success": true,
  "message": "Variants retrieved",
  "data": [
    {
      "id": "bv_gen3_lc4c",
      "year_id": "by_2024_classic_350",
      "name": "Gen 3 LC4c",
      "engine": "398.6cc Single",
      "cc": 399
    }
  ]
}
```

### Check Compatibility
```
GET /api/v1/compatibility/check
```
**Query Parameters:**
- `product_id` (required)
- `bike_brand_id` (required)
- `bike_model_id` (required)
- `bike_year` (required)
- `bike_variant_id` (optional)

**Response (200):**
```json
{
  "success": true,
  "message": "Compatibility checked",
  "data": {
    "compatible": true,
    "status": "confirmed",
    "message": "This part is confirmed compatible with your motorcycle",
    "matched_variant": {
      "brand_id": "bb_ktm",
      "brand_name": "KTM",
      "model_id": "bm_duke_390",
      "model_name": "390 Duke",
      "year": 2024,
      "variant": "Gen 3 LC4c"
    }
  }
}
```

---

## 6. Customer Garage APIs

### List Saved Bikes
```
GET /api/v1/garage
```
**Response (200):**
```json
{
  "success": true,
  "message": "Garage retrieved",
  "data": [
    {
      "id": "cb_abc123",
      "brand_id": "bb_ktm",
      "brand_name": "KTM",
      "model_id": "bm_duke_390",
      "model_name": "390 Duke",
      "year_id": "by_2024_duke_390",
      "year": 2024,
      "variant_id": "bv_gen3_lc4c",
      "variant_name": "Gen 3 LC4c",
      "is_primary": true,
      "added_at": "2026-10-01T10:00:00Z"
    }
  ]
}
```

### Add Bike to Garage
```
POST /api/v1/garage
```
**Request:**
```json
{
  "brand_id": "bb_ktm",
  "model_id": "bm_duke_390",
  "year_id": "by_2024_duke_390",
  "variant_id": "bv_gen3_lc4c",
  "is_primary": true
}
```
**Response (201):**
```json
{
  "success": true,
  "message": "Bike added to garage",
  "data": { ... }
}
```

### Remove Bike from Garage
```
DELETE /api/v1/garage/{bike_id}
```
**Response (204):** No content

### Set Primary Bike
```
PATCH /api/v1/garage/{bike_id}/primary
```
**Response (200):**
```json
{
  "success": true,
  "message": "Primary bike updated",
  "data": { ... }
}
```

### Get Compatible Parts for Primary Bike
```
GET /api/v1/garage/compatible-parts
```
**Query Parameters:**
- `page` (default: 1)
- `limit` (default: 20)
- `category_id` (optional)

**Response (200):**
```json
{
  "success": true,
  "message": "Compatible parts retrieved",
  "data": [...],
  "meta": { "page": 1, "limit": 20, "total": 50, "total_pages": 3 }
}
```

---

## 7. Product Catalog APIs

### List Products
```
GET /api/v1/products
```
**Query Parameters:**
- `page` (default: 1)
- `limit` (default: 20, max: 100)
- `search` - Search in name, SKU, brand, category, OEM number
- `category_id` - Filter by category
- `brand_id` - Filter by brand
- `bike_brand_id` - Filter by bike brand compatibility
- `bike_model_id` - Filter by bike model compatibility
- `bike_year` - Filter by manufacturing year
- `is_oem` - `true` | `false` | omit for all
- `in_stock_only` - `true` | `false`
- `min_price` - Minimum selling price
- `max_price` - Maximum selling price
- `min_rating` - Minimum rating (1-5)
- `min_discount` - Minimum discount percentage
- `min_warranty` - Minimum warranty months
- `sort` - `featured` | `price_asc` | `price_desc` | `rating` | `newest` | `best_seller`
- `tags` - Comma-separated tags

**Response (200):**
```json
{
  "success": true,
  "message": "Products retrieved",
  "data": [
    {
      "id": "prod_abc123",
      "sku": "MP-BRM-001",
      "name": "Brembo Sintered Front Brake Pads",
      "short_description": "High-friction sintered road & track front brake pads",
      "brand_id": "br_brembo",
      "brand_name": "Brembo",
      "category_id": "cat_brake_parts",
      "category_name": "Brake Parts",
      "images": ["https://..."],
      "price": 2890,
      "original_price": 3400,
      "discount_percentage": 15,
      "stock": 24,
      "is_oem": false,
      "oem_part_number": "07BB37SA",
      "rating": 4.9,
      "review_count": 142,
      "is_new": false,
      "is_featured": true,
      "is_best_seller": true,
      "warranty_months": 12,
      "tags": ["Brake Parts", "Brembo", "Performance", "KTM"]
    }
  ],
  "meta": {
    "page": 1,
    "limit": 20,
    "total": 150,
    "total_pages": 8
  }
}
```

### Get Product Detail
```
GET /api/v1/products/{product_id}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Product retrieved",
  "data": {
    "id": "prod_abc123",
    "sku": "MP-BRM-001",
    "name": "Brembo Sintered Front Brake Pads",
    "description": "Full description...",
    "short_description": "High-friction sintered road & track front brake pads",
    "brand_id": "br_brembo",
    "brand_name": "Brembo",
    "category_id": "cat_brake_parts",
    "category_name": "Brake Parts",
    "subcategory_id": null,
    "images": ["https://...", "https://..."],
    "price": 2890,
    "original_price": 3400,
    "discount_percentage": 15,
    "cost_price": 2200,  // Only for admin
    "stock": 24,
    "min_stock_level": 5,
    "is_oem": false,
    "oem_part_number": "07BB37SA",
    "manufacturer_part_number": "BRM-SA-001",
    "barcode": "8901234567890",
    "hsn_code": "871410",
    "tax_rate": 18.00,
    "weight_grams": 450,
    "dimensions": {"length": 120, "width": 80, "height": 40},
    "warranty_months": 12,
    "return_eligible": true,
    "return_window_days": 10,
    "is_genuine_oem": false,
    "rating": 4.9,
    "review_count": 142,
    "is_new": false,
    "is_featured": true,
    "is_best_seller": true,
    "is_active": true,
    "specifications": {
      "Compound": "Sintered Metal",
      "Position": "Front Caliper",
      "Operating Temp": "Up to 650°C",
      "Origin": "Italy"
    },
    "compatible_bikes": [
      {
        "brand_id": "bb_ktm",
        "brand_name": "KTM",
        "model_id": "bm_duke_390",
        "model_name": "390 Duke",
        "year": 2024,
        "variant": "Gen 3 LC4c",
        "compatibility": "confirmed"
      }
    ],
    "tags": ["Brake Parts", "Brembo", "Performance", "KTM"],
    "seo_meta": {
      "title": "Brembo Sintered Front Brake Pads for KTM 390 Duke",
      "description": "Buy genuine Brembo brake pads...",
      "keywords": "Brembo, brake pads, KTM, 390 Duke"
    },
    "created_at": "2026-01-15T10:30:00Z",
    "updated_at": "2026-11-20T14:00:00Z"
  }
}
```

### Get Product by Slug
```
GET /api/v1/products/slug/{slug}
```
**Response (200):** Same as product detail

### Get Featured Products
```
GET /api/v1/products/featured
```
**Query Parameters:** `limit` (default: 10)

### Get Best Sellers
```
GET /api/v1/products/best-sellers
```
**Query Parameters:** `limit` (default: 10)

### Get New Arrivals
```
GET /api/v1/products/new-arrivals
```
**Query Parameters:** `limit` (default: 10)

### Get Related Products
```
GET /api/v1/products/{product_id}/related
```
**Query Parameters:** `limit` (default: 4)

### Search Suggestions
```
GET /api/v1/search/suggestions
```
**Query Parameters:** `q` (query string), `limit` (default: 10)
**Response (200):**
```json
{
  "success": true,
  "message": "Suggestions retrieved",
  "data": [
    { "type": "product", "text": "Brembo Brake Pads", "image": "https://...", "count": 5 },
    { "type": "bike", "text": "KTM 390 Duke", "image": "https://...", "count": 12 },
    { "type": "category", "text": "Brake Parts", "count": 45 },
    { "type": "brand", "text": "Brembo", "count": 12 },
    { "type": "sku", "text": "MP-BRM-001", "count": 1 },
    { "type": "oem", "text": "07BB37SA", "count": 1 }
  ]
}
```

---

## 8. Category APIs

### List Categories (Tree)
```
GET /api/v1/categories
```
**Query Parameters:** `include_subcategories` (default: true)
**Response (200):**
```json
{
  "success": true,
  "message": "Categories retrieved",
  "data": [
    {
      "id": "cat_engine_parts",
      "name": "Engine Parts",
      "slug": "engine-parts",
      "description": "Pistons, cylinder kits, gaskets, valves, and camshafts.",
      "image_url": "https://...",
      "icon": "Cog",
      "parent_id": null,
      "product_count": 148,
      "subcategories": [...],
      "is_active": true
    }
  ]
}
```

### Get Category Detail
```
GET /api/v1/categories/{category_id}
```

### Get Products in Category
```
GET /api/v1/categories/{category_id}/products
```
**Query Parameters:** Same as list products

---

## 9. Brand APIs

### List Brands
```
GET /api/v1/brands
```
**Query Parameters:** `is_oem` (optional), `page`, `limit`

### Get Brand Detail
```
GET /api/v1/brands/{brand_id}
```

### Get Products by Brand
```
GET /api/v1/brands/{brand_id}/products
```
**Query Parameters:** Same as list products

---

## 10. Cart APIs

### Get Cart
```
GET /api/v1/cart
```
**Response (200):**
```json
{
  "success": true,
  "message": "Cart retrieved",
  "data": {
    "id": "cart_abc123",
    "items": [
      {
        "id": "ci_abc123",
        "product_id": "prod_abc123",
        "product": { ... },  // Full product object
        "quantity": 2,
        "selected_variant": null,
        "added_at": "2026-12-18T09:00:00Z",
        "price_at_add": 2890,
        "current_price": 2890,
        "stock_available": 24
      }
    ],
    "coupon_code": "RIDE10",
    "coupon_discount": 289,
    "subtotal": 5780,
    "discount": 289,
    "shipping": 0,
    "tax": 988,
    "total": 6479,
    "item_count": 2,
    "updated_at": "2026-12-18T09:30:00Z"
  }
}
```

### Add Item to Cart
```
POST /api/v1/cart/items
```
**Request:**
```json
{
  "product_id": "prod_abc123",
  "quantity": 1,
  "selected_variant": null
}
```
**Response (201):**
```json
{
  "success": true,
  "message": "Item added to cart",
  "data": { ... }  // Updated cart
}
```

### Update Cart Item Quantity
```
PATCH /api/v1/cart/items/{product_id}
```
**Request:**
```json
{
  "quantity": 3
}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Cart updated",
  "data": { ... }
}
```

### Remove Item from Cart
```
DELETE /api/v1/cart/items/{product_id}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Item removed from cart",
  "data": { ... }
}
```

### Clear Cart
```
DELETE /api/v1/cart
```
**Response (200):**
```json
{
  "success": true,
  "message": "Cart cleared",
  "data": { "items": [], "coupon_code": null, "subtotal": 0, "total": 0 }
}
```

### Apply Coupon
```
POST /api/v1/cart/coupon
```
**Request:**
```json
{
  "code": "RIDE10"
}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Coupon applied",
  "data": { ... }  // Updated cart with discount
}
```

### Remove Coupon
```
DELETE /api/v1/cart/coupon
```
**Response (200):**
```json
{
  "success": true,
  "message": "Coupon removed",
  "data": { ... }
}
```

---

## 11. Wishlist APIs

### Get Wishlist
```
GET /api/v1/wishlist
```
**Response (200):**
```json
{
  "success": true,
  "message": "Wishlist retrieved",
  "data": [
    {
      "id": "wi_abc123",
      "product_id": "prod_abc123",
      "product": { ... },
      "added_at": "2026-12-10T10:00:00Z"
    }
  ]
}
```

### Add to Wishlist
```
POST /api/v1/wishlist/items
```
**Request:**
```json
{
  "product_id": "prod_abc123"
}
```
**Response (201):**
```json
{
  "success": true,
  "message": "Added to wishlist",
  "data": { ... }
}
```

### Remove from Wishlist
```
DELETE /api/v1/wishlist/items/{product_id}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Removed from wishlist"
}
```

### Move to Cart
```
POST /api/v1/wishlist/items/{product_id}/move-to-cart
```
**Response (200):**
```json
{
  "success": true,
  "message": "Moved to cart",
  "data": { ... }  // Updated cart
}
```

### Check Wishlist Status
```
GET /api/v1/wishlist/check/{product_id}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Wishlist status checked",
  "data": { "is_wishlisted": true }
}
```

---

## 12. Checkout APIs

### Validate Checkout
```
POST /api/v1/checkout/validate
```
**Request:**
```json
{
  "address_id": "addr_abc123",
  "coupon_code": "RIDE10",
  "delivery_method": "express",
  "payment_method": "cod"
}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Checkout validation passed",
  "data": {
    "valid": true,
    "address": { ... },
    "delivery_serviceable": true,
    "estimated_delivery_date": "2026-12-20",
    "inventory_reserved": true,
    "reservation_expires_at": "2026-12-18T10:30:00Z"
  }
}
```

### Calculate Totals
```
POST /api/v1/checkout/calculate
```
**Request:**
```json
{
  "address_id": "addr_abc123",
  "coupon_code": "RIDE10",
  "delivery_method": "express",
  "payment_method": "cod"
}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Totals calculated",
  "data": {
    "subtotal": 5780,
    "discount": 289,
    "shipping": 149,
    "tax": 1014,
    "total": 6654,
    "item_count": 2,
    "breakdown": {
      "items": [
        { "product_id": "prod_abc123", "quantity": 2, "price": 2890, "total": 5780 }
      ],
      "coupon": { "code": "RIDE10", "type": "percentage", "value": 10, "discount": 289 },
      "shipping": { "method": "express", "cost": 149 },
      "tax": { "rate": 18, "taxable_amount": 5631, "amount": 1014 }
    }
  }
}
```

### Place Order
```
POST /api/v1/orders
```
**Headers:** `Idempotency-Key: <unique_key>` (required)
**Request:**
```json
{
  "address_id": "addr_abc123",
  "coupon_code": "RIDE10",
  "delivery_method": "express",
  "payment_method": "cod",
  "notes": "Please deliver before 6 PM"
}
```
**Response (201):**
```json
{
  "success": true,
  "message": "Order placed successfully",
  "data": {
    "id": "ord_abc123",
    "order_number": "ORD-2026-1001",
    "status": "confirmed",
    "payment_method": "cod",
    "payment_status": "pending",
    "total": 6654,
    "estimated_delivery_date": "2026-12-20",
    "created_at": "2026-12-18T09:30:00Z"
  }
}
```

---

## 13. Order APIs

### List Orders (Customer)
```
GET /api/v1/orders
```
**Query Parameters:**
- `page`, `limit`
- `status` - `pending` | `confirmed` | `processing` | `packed` | `ready_for_pickup` | `assigned` | `picked_up` | `out_for_delivery` | `delivered` | `delivery_failed` | `rescheduled` | `cancelled` | `return_requested` | `return_approved` | `return_rejected` | `return_picked_up` | `returned`
- `date_from`, `date_to`
- `search` - Search in order number, product names

**Response (200):**
```json
{
  "success": true,
  "message": "Orders retrieved",
  "data": [
    {
      "id": "ord_abc123",
      "order_number": "ORD-2026-1001",
      "status": "delivered",
      "payment_method": "cod",
      "payment_status": "paid",
      "subtotal": 5780,
      "discount": 289,
      "shipping": 149,
      "tax": 1014,
      "total": 6654,
      "items_count": 2,
      "shipping_address": { ... },
      "tracking_number": "BD123456789IN",
      "estimated_delivery_date": "2026-12-20",
      "created_at": "2026-12-18T09:30:00Z",
      "timeline": [
        { "status": "pending", "title": "Order Placed", "completed": true, "timestamp": "..." },
        { "status": "confirmed", "title": "Order Confirmed", "completed": true, "timestamp": "..." },
        { "status": "delivered", "title": "Delivered", "completed": true, "timestamp": "..." }
      ]
    }
  ],
  "meta": { "page": 1, "limit": 10, "total": 25, "total_pages": 3 }
}
```

### Get Order Detail
```
GET /api/v1/orders/{order_id}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Order retrieved",
  "data": {
    "id": "ord_abc123",
    "order_number": "ORD-2026-1001",
    "status": "delivered",
    "payment_method": "cod",
    "payment_status": "paid",
    "subtotal": 5780,
    "discount": 289,
    "shipping": 149,
    "tax": 1014,
    "total": 6654,
    "items": [
      {
        "id": "oi_abc123",
        "product_id": "prod_abc123",
        "product_name": "Brembo Brake Pads",
        "product_image": "https://...",
        "brand_name": "Brembo",
        "quantity": 2,
        "price": 2890,
        "total": 5780
      }
    ],
    "shipping_address": { ... },
    "billing_address": { ... },
    "tracking_number": "BD123456789IN",
    "estimated_delivery_date": "2026-12-20",
    "delivered_at": "2026-12-20T14:30:00Z",
    "created_at": "2026-12-18T09:30:00Z",
    "updated_at": "2026-12-20T14:30:00Z",
    "timeline": [
      { "id": "tl_1", "status": "pending", "title": "Order Placed", "description": "Order received at MOTOPARTS", "timestamp": "2026-12-18T09:30:00Z", "completed": true },
      { "id": "tl_2", "status": "confirmed", "title": "Order Confirmed", "description": "Payment & stock confirmed", "timestamp": "2026-12-18T10:00:00Z", "completed": true },
      { "id": "tl_3", "status": "shipped", "title": "Dispatched", "description": "AWB: BD123456789IN", "timestamp": "2026-12-19T08:00:00Z", "completed": true },
      { "id": "tl_4", "status": "delivered", "title": "Delivered", "description": "Handed over to customer", "timestamp": "2026-12-20T14:30:00Z", "completed": true }
    ],
    "cancellation_reason": null,
    "return_info": null
  }
}
```

### Cancel Order
```
POST /api/v1/orders/{order_id}/cancel
```
**Request:**
```json
{
  "reason": "Changed mind",
  "reason_detail": "Found better price elsewhere"
}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Order cancelled",
  "data": { ... }  // Updated order with cancelled status
}
```

### Download Invoice
```
GET /api/v1/orders/{order_id}/invoice
```
**Response:** PDF file download

---

## 14. Payment APIs (COD)

### Get Payment Status
```
GET /api/v1/payments/{order_id}
```
**Response (200):**
```json
{
  "success": true,
  "message": "Payment status retrieved",
  "data": {
    "id": "pay_abc123",
    "order_id": "ord_abc123",
    "method": "cod",
    "status": "pending",
    "amount": 6654,
    "collected_amount": 0,
    "created_at": "2026-12-18T09:30:00Z",
    "paid_at": null
  }
}
```

### Confirm COD Collection (Delivery Only)
```
POST /api/v1/payments/{order_id}/cod/confirm
```
**Headers:** `Authorization: Bearer <delivery_token>`
**Request:**
```json
{
  "collected_amount": 6654,
  "notes": "Collected from customer"
}
```
**Response (200):**
```json
{
  "success": true,
  "message": "COD collection confirmed",
  "data": {
    "id": "pay_abc123",
    "status": "paid",
    "collected_amount": 6654,
    "paid_at": "2026-12-20T14:30:00Z"
  }
}
```

### Payment History (Customer)
```
GET /api/v1/payments/history
```
**Query Parameters:** `page`, `limit`, `status`

---

## 15. Delivery APIs

### List Assigned Orders (Delivery)
```
GET /api/v1/delivery/assigned-orders
```
**Query Parameters:** `status` (filter), `page`, `limit`

### Get Delivery Order Detail
```
GET /api/v1/delivery/orders/{order_id}
```
**Response includes:** Full customer details, address with navigation link, items, COD amount, delivery instructions

### Confirm Pickup
```
POST /api/v1/delivery/orders/{order_id}/pickup
```
**Request:**
```json
{
  "picked_up_at": "2026-12-19T08:00:00Z",
  "warehouse_id": "wh_blr",
  "notes": "Picked up from Bengaluru hub"
}
```

### Mark Out for Delivery
```
POST /api/v1/delivery/orders/{order_id}/out-for-delivery
```

### Complete Delivery (with OTP)
```
POST /api/v1/delivery/orders/{order_id}/deliver
```
**Request:**
```json
{
  "otp": "123456",
  "delivered_at": "2026-12-20T14:30:00Z",
  "proof_images": ["https://..."],
  "customer_signature": "base64_encoded",
  "cod_collected": true,
  "collected_amount": 6654
}
```

### Report Failed Delivery
```
POST /api/v1/delivery/orders/{order_id}/failed
```
**Request:**
```json
{
  "reason": "customer_unavailable",
  "reason_detail": "Customer not at address, phone not reachable",
  "attempted_at": "2026-12-20T14:00:00Z",
  "reschedule_requested": true,
  "preferred_date": "2026-12-21"
}
```

### Upload Delivery Proof
```
POST /api/v1/delivery/orders/{order_id}/proof
```
**Request:** Multipart form with images

### Delivery History
```
GET /api/v1/delivery/history
```

### Cash Settlements
```
GET /api/v1/delivery/settlements
```

---

## 16. Returns & Refunds APIs

### Request Return
```
POST /api/v1/returns
```
**Request:**
```json
{
  "order_id": "ord_abc123",
  "items": [
    { "order_item_id": "oi_abc123", "quantity": 1, "reason": "defective", "reason_detail": "Brake pads making noise" }
  ],
  "images": ["https://..."],
  "preferred_pickup_date": "2026-12-22"
}
```

### List Returns (Customer)
```
GET /api/v1/returns
```

### Get Return Detail
```
GET /api/v1/returns/{return_id}
```

### Approve Return (Admin)
```
POST /api/v1/admin/returns/{return_id}/approve
```

### Reject Return (Admin)
```
POST /api/v1/admin/returns/{return_id}/reject
```
**Request:**
```json
{
  "reason": "Item not in original condition",
  "notes": "Packaging damaged"
}
```

### Schedule Return Pickup (Admin)
```
POST /api/v1/admin/returns/{return_id}/pickup
```

### Process Refund
```
POST /api/v1/admin/refunds/{return_id}/process
```

---

## 17. Reviews APIs

### List Product Reviews
```
GET /api/v1/products/{product_id}/reviews
```
**Query Parameters:** `page`, `limit`, `rating`, `verified_only`

### Submit Review
```
POST /api/v1/products/{product_id}/reviews
```
**Request:**
```json
{
  "rating": 5,
  "title": "Excellent product",
  "comment": "Perfect fit for my 390 Duke",
  "images": ["https://..."]
}
```
**Requirement:** Only verified purchasers (delivered orders) can review

### Update Review
```
PATCH /api/v1/reviews/{review_id}
```

### Delete Review
```
DELETE /api/v1/reviews/{review_id}
```

---

## 18. Notifications APIs

### List Notifications
```
GET /api/v1/notifications
```
**Query Parameters:** `page`, `limit`, `unread_only`

### Mark as Read
```
PATCH /api/v1/notifications/{notification_id}/read
```

### Mark All as Read
```
PATCH /api/v1/notifications/read-all
```

---

## 19. Admin APIs

### Dashboard
```
GET /api/v1/admin/dashboard
```
**Query Parameters:** `date_from`, `date_to`, `period` (today|week|month|year|custom)

**Response includes:** KPIs, charts data, recent orders, low stock alerts, pending items

### Admin Product Management
```
GET    /api/v1/admin/products          # List with admin filters
POST   /api/v1/admin/products          # Create
GET    /api/v1/admin/products/{id}     # Get
PATCH  /api/v1/admin/products/{id}     # Update
DELETE /api/v1/admin/products/{id}     # Deactivate
POST   /api/v1/admin/products/bulk-import
GET    /api/v1/admin/products/export
```

### Admin Category Management
```
GET    /api/v1/admin/categories
POST   /api/v1/admin/categories
GET    /api/v1/admin/categories/{id}
PATCH  /api/v1/admin/categories/{id}
DELETE /api/v1/admin/categories/{id}
```

### Admin Brand Management
```
GET    /api/v1/admin/brands
POST   /api/v1/admin/brands
GET    /api/v1/admin/brands/{id}
PATCH  /api/v1/admin/brands/{id}
DELETE /api/v1/admin/brands/{id}
```

### Admin Bike Management
```
GET    /api/v1/admin/bike-brands
POST   /api/v1/admin/bike-brands
GET    /api/v1/admin/bike-brands/{id}
PATCH  /api/v1/admin/bike-brands/{id}
DELETE /api/v1/admin/bike-brands/{id}

GET    /api/v1/admin/bike-brands/{brand_id}/models
POST   /api/v1/admin/bike-brands/{brand_id}/models
GET    /api/v1/admin/bike-models/{id}
PATCH  /api/v1/admin/bike-models/{id}
DELETE /api/v1/admin/bike-models/{id}

GET    /api/v1/admin/bike-models/{model_id}/years
POST   /api/v1/admin/bike-models/{model_id}/years
GET    /api/v1/admin/bike-years/{id}
PATCH  /api/v1/admin/bike-years/{id}
DELETE /api/v1/admin/bike-years/{id}

GET    /api/v1/admin/bike-years/{year_id}/variants
POST   /api/v1/admin/bike-years/{year_id}/variants
GET    /api/v1/admin/bike-variants/{id}
PATCH  /api/v1/admin/bike-variants/{id}
DELETE /api/v1/admin/bike-variants/{id}
```

### Admin Compatibility Management
```
GET    /api/v1/admin/compatibility
POST   /api/v1/admin/compatibility
DELETE /api/v1/admin/compatibility/{id}
POST   /api/v1/admin/compatibility/bulk
```

### Admin Inventory Management
```
GET    /api/v1/admin/inventory
PATCH  /api/v1/admin/inventory/{product_id}/adjust
GET    /api/v1/admin/inventory/low-stock
GET    /api/v1/admin/inventory/out-of-stock
GET    /api/v1/admin/inventory/history/{product_id}
```

### Admin Order Management
```
GET    /api/v1/admin/orders
GET    /api/v1/admin/orders/{id}
PATCH  /api/v1/admin/orders/{id}/status
POST   /api/v1/admin/orders/{id}/assign-delivery
GET    /api/v1/admin/orders/{id}/timeline
```

### Admin Customer Management
```
GET    /api/v1/admin/customers
GET    /api/v1/admin/customers/{id}
PATCH  /api/v1/admin/customers/{id}/status
GET    /api/v1/admin/customers/{id}/orders
GET    /api/v1/admin/customers/{id}/addresses
```

### Admin Delivery Management
```
GET    /api/v1/admin/delivery-personnel
POST   /api/v1/admin/delivery-personnel
GET    /api/v1/admin/delivery-personnel/{id}
PATCH  /api/v1/admin/delivery-personnel/{id}
PATCH  /api/v1/admin/delivery-personnel/{id}/status
GET    /api/v1/admin/delivery-personnel/{id}/performance
GET    /api/v1/admin/delivery-personnel/{id}/settlements
```

### Admin Returns Management
```
GET    /api/v1/admin/returns
GET    /api/v1/admin/returns/{id}
POST   /api/v1/admin/returns/{id}/approve
POST   /api/v1/admin/returns/{id}/reject
POST   /api/v1/admin/returns/{id}/pickup
```

### Admin Coupon Management
```
GET    /api/v1/admin/coupons
POST   /api/v1/admin/coupons
GET    /api/v1/admin/coupons/{id}
PATCH  /api/v1/admin/coupons/{id}
DELETE /api/v1/admin/coupons/{id}
```

### Admin Banner Management
```
GET    /api/v1/admin/banners
POST   /api/v1/admin/banners
GET    /api/v1/admin/banners/{id}
PATCH  /api/v1/admin/banners/{id}
DELETE /api/v1/admin/banners/{id}
```

### Admin Review Moderation
```
GET    /api/v1/admin/reviews
PATCH  /api/v1/admin/reviews/{id}/approve
PATCH  /api/v1/admin/reviews/{id}/reject
```

### Admin Shipping Management
```
GET    /api/v1/admin/shipping-zones
POST   /api/v1/admin/shipping-zones
GET    /api/v1/admin/shipping-zones/{id}
PATCH  /api/v1/admin/shipping-zones/{id}
DELETE /api/v1/admin/shipping-zones/{id}

GET    /api/v1/admin/serviceable-postcodes
POST   /api/v1/admin/serviceable-postcodes
DELETE /api/v1/admin/serviceable-postcodes/{pincode}
```

### Admin Settings
```
GET    /api/v1/admin/settings
PATCH  /api/v1/admin/settings
```

### Admin Reports
```
GET /api/v1/admin/reports/sales
GET /api/v1/admin/reports/orders
GET /api/v1/admin/reports/products
GET /api/v1/admin/reports/customers
GET /api/v1/admin/reports/inventory
GET /api/v1/admin/reports/delivery-performance
GET /api/v1/admin/reports/financial
```

### Admin Audit Logs
```
GET /api/v1/admin/audit-logs
```
**Query Parameters:** `page`, `limit`, `user_id`, `action`, `resource`, `date_from`, `date_to`

---

## 20. File Upload APIs

### Upload Image
```
POST /api/v1/uploads/image
```
**Request:** Multipart form with `file` and `folder` (products|categories|brands|banners|delivery_proofs|invoices)
**Response (200):**
```json
{
  "success": true,
  "message": "Image uploaded",
  "data": {
    "url": "https://bucket.s3.region.amazonaws.com/products/prod_abc123/image.jpg",
    "path": "products/prod_abc123/image.jpg",
    "size": 245760,
    "mime_type": "image/jpeg"
  }
}
```

### Upload Document
```
POST /api/v1/uploads/document
```
**Request:** Multipart form with `file` and `folder`

---

## 21. Health Check APIs

### Liveness
```
GET /health/live
```
**Response (200):**
```json
{ "status": "alive" }
```

### Readiness
```
GET /health/ready
```
**Response (200):**
```json
{
  "status": "ready",
  "checks": {
    "database": "healthy",
    "redis": "healthy",
    "storage": "healthy"
  }
}
```

### Full Health
```
GET /health
```
**Response (200):**
```json
{
  "status": "healthy",
  "version": "1.0.0",
  "environment": "production",
  "uptime_seconds": 3600,
  "checks": { ... }
}
```

---

## 22. Rate Limiting

| Endpoint Category | Limit | Window |
|-------------------|-------|--------|
| Auth (send-otp) | 5 | 1 hour per email/IP |
| Auth (verify-otp) | 10 | 5 minutes per challenge |
| Auth (login) | 10 | 15 minutes per email/IP |
| API (general) | 100 | 1 minute per user |
| API (search) | 30 | 1 minute per user |
| File Upload | 20 | 1 hour per user |

---

## 23. Error Codes Reference

| Code | HTTP Status | Description |
|------|-------------|-------------|
| VALIDATION_ERROR | 400 | Request validation failed |
| UNAUTHORIZED | 401 | Invalid or missing authentication |
| FORBIDDEN | 403 | Insufficient permissions |
| NOT_FOUND | 404 | Resource not found |
| CONFLICT | 409 | Resource conflict (duplicate) |
| UNPROCESSABLE_ENTITY | 422 | Business rule violation |
| RATE_LIMITED | 429 | Too many requests |
| INTERNAL_ERROR | 500 | Unexpected server error |
| SERVICE_UNAVAILABLE | 503 | Dependency unavailable |
| OTP_EXPIRED | 400 | OTP has expired |
| OTP_INVALID | 400 | OTP is incorrect |
| OTP_MAX_ATTEMPTS | 400 | Maximum verification attempts exceeded |
| OTP_RESEND_COOLDOWN | 400 | Resend cooldown active |
| INSUFFICIENT_STOCK | 409 | Not enough inventory |
| INVALID_STATUS_TRANSITION | 422 | Order status transition not allowed |
| COUPON_INVALID | 400 | Coupon code invalid/expired |
| COUPON_LIMIT_EXCEEDED | 400 | Coupon usage limit reached |
| ADDRESS_NOT_SERVICEABLE | 400 | Delivery not available to address |
| ORDER_NOT_CANCELLABLE | 422 | Order cannot be cancelled at current stage |
| RETURN_NOT_ELIGIBLE | 422 | Item not eligible for return |
| REFUND_ALREADY_PROCESSED | 409 | Refund already issued |
| DELIVERY_OTP_INVALID | 400 | Delivery OTP incorrect |
| DELIVERY_OTP_EXPIRED | 400 | Delivery OTP expired |

---

*This document defines the complete API contract for the MotoParts backend. All APIs must be implemented with proper validation, authentication, authorization, and error handling as specified.*