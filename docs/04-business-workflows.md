# Business Workflows Document

## Complete Business Logic & Workflow Definitions for MotoParts

---

## 1. Customer Authentication Workflow (Email OTP Only)

### 1.1 Send OTP Flow
```
Customer enters email
    │
    ▼
Validate email format & normalize (lowercase, trim)
    │
    ▼
Check rate limits:
  - Max 5 OTP requests per hour per email
  - Max 10 OTP requests per hour per IP
  - 60-second cooldown between requests for same email
    │
    ▼
Generate cryptographically secure 6-digit OTP
    │
    ▼
Hash OTP with Argon2 (store only hash)
    │
    ▼
Create OTP challenge record:
  - email, otp_hash, purpose=customer_login
  - expires_at = NOW() + 5 minutes
  - max_attempts = 5
  - ip_address, user_agent
    │
    ▼
Send HTML email via SMTP (async via Celery)
    │
    ▼
Return challenge_id, expires_in, resend_after
```

### 1.2 Verify OTP Flow
```
Customer submits email + OTP + challenge_id
    │
    ▼
Validate challenge exists, not consumed, not expired
    │
    ▼
Increment attempts counter
    │
    ▼
Verify OTP against stored hash (constant-time comparison)
    │
    ├── Invalid OTP & attempts < max_attempts
    │     │
    │     ▼
    │     Return error with remaining attempts
    │
    ├── Invalid OTP & attempts >= max_attempts
    │     │
    │     ▼
    │     Mark challenge as consumed
    │     Return error: max attempts exceeded
    │
    └── Valid OTP
          │
          ▼
          Mark challenge as consumed (consumed_at = NOW())
          Invalidate any other active challenges for this email
          │
          ▼
          Check if user exists with this email
          │
          ├── New Customer (not exists)
          │     │
          │     ▼
          │     Create user record:
          │       - email, role=customer, status=active
          │       - email_verified=true
          │       - name from email prefix or "Customer"
          │     Create customer_profile
          │     Send welcome email (async)
          │
          └── Existing Customer
                │
                ▼
                Update last_login_at
                Update failed_login_attempts = 0
          │
          ▼
          Generate JWT tokens:
            - Access token: 15 min expiry, RS256
            - Refresh token: 30 days expiry, rotated
          Create refresh_session record
          │
          ▼
          Return tokens + user profile + is_new_customer flag
```

### 1.3 Resend OTP Flow
```
Customer requests resend (with challenge_id)
    │
    ▼
Validate challenge exists, not consumed
    │
    ▼
Check 60-second cooldown since created_at
    │
    ▼
Generate new OTP, hash it
    │
    ▼
Update challenge:
  - otp_hash = new hash
  - expires_at = NOW() + 5 minutes
  - attempts = 0 (reset attempts on resend)
  - previous OTP invalidated
    │
    ▼
Send new email (async)
    │
    ▼
Return new challenge_id, expires_in, resend_after
```

---

## 2. Admin & Delivery Authentication Workflow

### 2.1 Login Flow (Email + Password)
```
Submit email + password
    │
    ▼
Validate email format
    │
    ▼
Find user by email_normalized
    │
    ├── Not found OR role mismatch
    │     │
    │     ▼
    │     Generic error: "Invalid credentials" (prevent enumeration)
    │
    └── Found with correct role (admin/delivery)
          │
          ▼
          Check account status (active, not blocked)
          │
          ▼
          Verify password with Argon2
          │
          ├── Invalid password
          │     │
          │     ▼
          │     Increment failed_login_attempts
          │     If attempts >= 5: lock for 15 minutes
          │     Generic error: "Invalid credentials"
          │
          └── Valid password
                │
                ▼
                Reset failed_login_attempts = 0
                Update last_login_at
                Generate JWT tokens (access 15min, refresh 30 days)
                Create refresh_session
                For delivery: include delivery_profile in response
                │
                ▼
                Return tokens + user profile
```

### 2.2 Password Reset Flow (Admin/Delivery)
```
Request reset with email + role
    │
    ▼
Find user by email + role
    │
    ├── Not found
    │     │
    │     ▼
    │     Generic success: "If account exists, reset link sent" (no enumeration)
    │
    └── Found
          │
          ▼
          Generate secure reset token (32 bytes)
          Hash token (SHA-256)
          Store in password_reset_tokens:
            - user_id, token_hash, expires_at = NOW() + 1 hour
          Send reset email with link containing raw token (async)
          │
          ▼
          Generic success response
```

---

## 3. Customer Profile Management

### 3.1 Profile Update
```
Authenticated customer PATCH /customers/me
    │
    ▼
Validate: name (2-100 chars), phone (Indian format)
    │
    ▼
Update users table
    │
    ▼
Return updated profile
```

### 3.2 Address Management

#### Create Address
```
POST /addresses with address data
    │
    ▼
Validate required fields, pincode format (6 digits)
    │
    ▼
Check serviceability (async lookup in serviceable_postcodes)
    │
    ▼
If is_default=true: unset other defaults for this user+type
    │
    ▼
Insert address record
    │
    ▼
Return created address
```

#### Update Address
```
PATCH /addresses/{id}
    │
    ▼
Verify ownership (address.user_id = current_user.id)
    │
    ▼
Validate fields
    │
    ▼
If changing to default: unset other defaults
    │
    ▼
Update address (preserve created_at)
    │
    ▼
Return updated address
```

#### Delete Address
```
DELETE /addresses/{id}
    │
    ▼
Verify ownership
    │
    ▼
Check if address used in pending orders
    │
    ├── Used in pending/processing orders
    │     │
    │     ▼
    │     Soft delete (deleted_at = NOW())
    │
    └── Not used
          │
          ▼
          Hard delete or soft delete
```

---

## 4. Bike & Compatibility Management

### 4.1 Garage (Customer Bike Management)

#### Add Bike
```
POST /garage with brand_id, model_id, year_id, variant_id
    │
    ▼
Validate all IDs exist and form valid hierarchy
    │
    ▼
If is_primary=true or first bike: unset other primary bikes
    │
    ▼
Insert customer_bikes record
    │
    ▼
Return created record with full bike details
```

#### Compatibility Check
```
GET /compatibility/check?product_id=X&bike_brand_id=Y&bike_model_id=Z&bike_year=2024&bike_variant_id=W
    │
    ▼
Query product_compatibilities for exact match
    │
    ├── Exact match found
    │     │
    │     ▼
    │     Return compatibility status (confirmed/unverified/incompatible)
    │
    ├── No exact match, but brand+model match
    │     │
    │     ▼
    │     Return "unverified" with brand/model match info
    │
    └── No match
          │
          ▼
          Return "incompatible"
```

---

## 5. Product Catalog Workflow

### 5.1 Product Listing (Public)
```
GET /products with filters
    │
    ▼
Build query with:
  - Full-text search on name, description, SKU, OEM number
  - Category filter (including subcategories)
  - Brand filter
  - Bike compatibility filter (join product_compatibilities)
  - Price range, rating, discount, warranty, OEM/aftermarket
  - Stock filter (in_stock_only)
  - Sorting (featured, price, rating, newest, best_seller)
  - Pagination
    │
    ▼
Execute with proper indexes
    │
    ▼
Return paginated results with meta
    │
    ▼
Cache popular queries in Redis (TTL 5 min)
```

### 5.2 Product Detail (Public)
```
GET /products/{id}
    │
    ▼
Fetch product with:
  - Images (ordered)
  - Specifications
  - Compatible bikes (with full hierarchy)
  - Reviews (approved only, paginated)
  - Related products (same category, exclude self)
    │
    ▼
Increment view_count (async, debounced)
    │
    ▼
Return full product detail
```

### 5.3 Product CRUD (Admin)

#### Create Product
```
POST /admin/products
    │
    ▼
Validate all required fields
  - SKU unique
  - Brand, category exist
  - Price >= 0, original_price >= price
  - stock >= 0
  - tax_rate valid
    │
    ▼
Generate slug from name (unique)
    │
    ▼
Insert product
    │
    ▼
Insert specifications
    │
    ▼
Insert images (primary first)
    │
    ▼
Insert compatibilities (if provided)
    │
    ▼
Create inventory record (available = stock_quantity)
    │
    ▼
Return created product
```

#### Update Product
```
PATCH /admin/products/{id}
    │
    ▼
Fetch existing product
    │
    ▼
Validate changes
    │
    ▼
If price/original_price changed: update discount_percentage
    │
    ▼
If stock changed: update inventory.available_quantity
    │
    ▼
Update product, specs, images, compatibilities
    │
    ▼
Return updated product
```

---

## 6. Inventory Management Workflow

### 6.1 Stock Tracking
```
Inventory tracks per product (per warehouse):
  - available_quantity: Ready to sell
  - reserved_quantity: Held for pending orders/carts
  - damaged_quantity: Unsellable
  - returned_quantity: Awaiting inspection
```

### 6.2 Reservation Flow (On Order Creation)
```
Create order transaction:
    │
    ▼
For each order item:
    │
    ▼
BEGIN TRANSACTION
    │
    ▼
Lock inventory row (SELECT ... FOR UPDATE)
    │
    ▼
Check: available_quantity >= quantity
    │
    ├── Insufficient
    │     │
    │     ▼
    │     ROLLBACK, raise InsufficientStockError
    │
    └── Sufficient
          │
          ▼
          Decrement available_quantity
          Increment reserved_quantity
          Create inventory_reservation:
            - product_id, quantity, reference_type='order'
            - reference_id=order_id, expires_at=NOW()+15min
          Create inventory_transaction:
            - type='reservation', quantity_change=-quantity
          COMMIT
```

### 6.3 Reservation Release (On Order Cancel/Expire)
```
Order cancelled or payment expired:
    │
    ▼
For each reservation:
    │
    ▼
BEGIN TRANSACTION
    │
    ▼
Lock inventory row
    │
    ▼
Increment available_quantity
    Decrement reserved_quantity
    Update reservation: released_at=NOW(), release_reason='cancelled'/'expired'
    Create inventory_transaction: type='reservation_release'
    COMMIT
```

### 6.4 Reservation Fulfillment (On Payment/Confirmation)
```
Order confirmed/paid:
    │
    ▼
For each reservation:
    │
    ▼
BEGIN TRANSACTION
    │
    ▼
Lock inventory row
    │
    ▼
Decrement reserved_quantity (already decremented available at reservation)
    Update reservation: fulfilled_at=NOW()
    Create inventory_transaction: type='reservation_fulfill' (qty_change=0, just audit)
    COMMIT
```

### 6.5 Return Inventory Restoration
```
Return approved & inspection passed:
    │
    ▼
BEGIN TRANSACTION
    │
    ▼
Lock inventory row
    │
    ▼
Increment available_quantity by restocked quantity
    Decrement returned_quantity
    Create inventory_transaction: type='return', quantity_change=+restocked
    COMMIT
```

### 6.6 Low Stock Alerts
```
Background job (daily):
    │
    ▼
Query: available_quantity <= reorder_point
    │
    ▼
For each: create notification for admin, send email
```

---

## 7. Cart & Wishlist Workflow

### 7.1 Cart Operations
```
Add to cart:
  - Validate product exists, active
  - Validate stock > 0
  - Get or create cart (user_id or session_id)
  - If item exists: increment quantity (max stock)
  - Else: create cart_item with price_at_add
  - Return updated cart with recalculated totals

Update quantity:
  - Validate quantity <= stock
  - If 0: remove item
  - Update cart_item
  - Recalculate totals

Apply coupon:
  - Validate coupon code, active, dates, usage limits
  - Validate min_order_amount met
  - Check per_user_limit not exceeded
  - Apply discount (percentage or fixed, respect max_discount)
  - Update cart.coupon_id
  - Recalculate totals
```

### 7.2 Cart Persistence
```
- Authenticated users: cart tied to user_id
- Anonymous users: cart tied to session_id (cookie)
- On login: merge anonymous cart into user cart (sum quantities, max stock)
- Cart expires after 30 days
```

### 7.3 Wishlist Operations
```
Toggle wishlist:
  - If exists: remove, return {wishlisted: false}
  - Else: add, return {wishlisted: true}

Move to cart:
  - Remove from wishlist
  - Add to cart (with current price, validate stock)
```

---

## 8. Checkout Engine Workflow

### 8.1 Validate Checkout
```
POST /checkout/validate
    │
    ▼
Validate user authenticated
    │
    ▼
Validate address_id belongs to user
    │
    ▼
Check address serviceability (pincode)
    │
    ▼
Get cart items
    │
    ▼
For each item:
  - Product exists, active
  - Stock >= quantity (check available_quantity)
  - Price hasn't changed significantly (warn if >5% diff)
    │
    ▼
Validate coupon (if provided)
    │
    ▼
Validate delivery method for address
    │
    ▼
Create inventory reservations (15 min expiry)
    │
    ▼
Return validation result with reservation IDs
```

### 8.2 Calculate Totals
```
POST /checkout/calculate
    │
    ▼
Subtotal = sum(price_at_add * quantity)
    │
    ▼
Discount = coupon calculation
    │
    ▼
Taxable = subtotal - discount
    │
    ▼
Tax = taxable * tax_rate (18% GST)
    │
    ▼
Shipping = 0 if subtotal >= free_threshold else base_shipping
         + express_surcharge if express
    │
    ▼
Total = taxable + tax + shipping
    │
    ▼
Return breakdown
```

### 8.3 Place Order (Idempotent)
```
POST /orders with Idempotency-Key header
    │
    ▼
Check idempotency_key in idempotency_keys table
    ├── Exists & not expired
    │     │
    │     ▼
    │     Return cached response
    │
    └── Not exists
          │
          ▼
          BEGIN TRANSACTION (SERIALIZABLE)
          │
          ▼
          Re-validate all (stock, prices, coupon, address)
          │
          ▼
          Create order:
            - Generate order_number
            - Snapshot addresses (shipping + billing)
            - Snapshot items (name, sku, price, original_price, tax_rate)
            - Apply coupon, create coupon_usage record
            - Status = 'confirmed' (or 'pending' for online payment)
          │
          ▼
          Create order_items
          │
          ▼
          Create order_addresses (shipping + billing)
          │
          ▼
          Create order_status_history (pending, confirmed)
          │
          ▼
          Fulfill inventory reservations (mark fulfilled)
          │
          ▼
          Create payment record (status=pending for COD)
          │
          ▼
          Clear cart items (purchased items)
          │
          ▼
          Store idempotency_key with response
          │
          ▼
          COMMIT
          │
          ▼
          Async: Send order confirmation email, notifications
          Async: Notify admin/new order webhook
          │
          ▼
          Return order summary
```

---

## 9. Order Lifecycle Workflow

### 9.1 Order State Machine
```
PENDING → CONFIRMED → PROCESSING → PACKED → READY_FOR_PICKUP → ASSIGNED → PICKED_UP → OUT_FOR_DELIVERY → DELIVERED
     │                                                                           │
     │                                                                           ▼
     │                                                                    DELIVERY_FAILED → RESCHEDULED
     │                                                                           │
     ▼                                                                           ▼
  CANCELLED                                                                  RETURN_REQUESTED → RETURN_APPROVED → RETURN_PICKED_UP → RETURNED
                                                                                     │
                                                                                     ▼
                                                                               RETURN_REJECTED
```

### 9.2 Valid Transitions
| From | To | Trigger | Actor |
|------|-----|---------|-------|
| pending | confirmed | Payment verified / COD | System |
| pending | cancelled | Customer cancel / Stock issue | Customer / Admin |
| confirmed | processing | Admin starts processing | Admin |
| processing | packed | Warehouse packs | Admin |
| packed | ready_for_pickup | Ready for delivery partner | Admin |
| ready_for_pickup | assigned | Admin assigns delivery | Admin |
| assigned | picked_up | Delivery confirms pickup | Delivery |
| picked_up | out_for_delivery | Delivery starts route | Delivery |
| out_for_delivery | delivered | OTP verified + COD collected | Delivery |
| out_for_delivery | delivery_failed | Delivery reports failure | Delivery |
| delivery_failed | rescheduled | Admin/customer reschedule | Admin / Customer |
| rescheduled | assigned | Re-assigned | Admin |
| * | cancelled | Customer request (before packed) | Customer |
| delivered | return_requested | Customer requests return | Customer |
| return_requested | return_approved | Admin approves | Admin |
| return_requested | return_rejected | Admin rejects | Admin |
| return_approved | return_picked_up | Delivery collects return | Delivery |
| return_picked_up | returned | Inspection passed + refund | Admin |

### 9.3 Status Update Flow (Admin)
```
PATCH /admin/orders/{id}/status
    │
    ▼
Validate transition allowed from current status
    │
    ▼
For specific transitions:
  - to assigned: require delivery_user_id
  - to cancelled: require cancellation_reason
  - to return_approved: create return record
    │
    ▼
Update order.status
    │
    ▼
Insert order_status_history
    │
    ▼
If cancelled before fulfillment: release inventory reservations
    │
    ▼
If delivered: update payment_status if COD
    │
    ▼
Send notification email to customer
    │
    ▼
Return updated order
```

---

## 10. Payment Workflow (COD)

### 10.1 COD Order Creation
```
Order created with payment_method=cod
    │
    ▼
Payment record created: status=pending, amount=order.total
    │
    ▼
Order.status = confirmed (not waiting for payment)
```

### 10.2 COD Collection (Delivery)
```
Delivery completes delivery with OTP verification
    │
    ▼
POST /payments/{order_id}/cod/confirm
    │
    ▼
Validate: delivery_user owns assignment, assignment status=out_for_delivery
    │
    ▼
Validate: collected_amount matches order.total (or partial with reason)
    │
    ▼
BEGIN TRANSACTION
    │
    ▼
Update payment: status=paid, collected_amount, paid_at=NOW()
    │
    ▼
Create payment_transaction: type=cod_collection, status=success
    │
    ▼
Update order: payment_status=paid
    │
    ▼
Create cash_settlement_item for delivery person
    │
    ▼
COMMIT
    │
    ▼
Async: Send payment confirmation email
```

### 10.3 Cash Settlement
```
Daily/Weekly: Delivery person submits settlement
    │
    ▼
Admin verifies: matches cash_settlement_items
    │
    ▼
Admin marks settlement verified/paid
    │
    ▼
Delivery person receives payment
```

---

## 11. Delivery Workflow

### 11.1 Assignment (Admin)
```
Admin views ready_for_pickup orders
    │
    ▼
Select order, choose delivery person
    │
    ▼
Create delivery_assignment:
  - order_id, delivery_user_id, status=assigned
  - assigned_by=admin_id
    │
    ▼
Update order: status=assigned
    │
    ▼
Send notification to delivery person (push/email/SMS)
```

### 11.2 Delivery Person Workflow
```
1. View assigned orders (status=assigned)
2. Confirm pickup:
   - POST /delivery/orders/{id}/pickup
   - Updates assignment: status=picked_up, pickup_confirmed_at
   - Updates order: status=picked_up
3. Mark out for delivery:
   - POST /delivery/orders/{id}/out-for-delivery
   - Updates assignment: status=out_for_delivery, out_for_delivery_at
   - Updates order: status=out_for_delivery
   - Triggers delivery OTP sent to customer (async)
4. At customer location:
   - Collect COD if applicable
   - Request customer OTP
   - POST /delivery/orders/{id}/deliver with OTP
   - Verify OTP (separate from auth OTP)
   - If valid: complete delivery, collect payment
5. If failed:
   - POST /delivery/orders/{id}/failed with reason
   - Updates assignment: status=failed, failure_reason
   - Updates order: status=delivery_failed
   - Optionally reschedule
```

### 11.3 Delivery OTP (Separate from Auth)
```
Triggered when assignment status → out_for_delivery
    │
    ▼
Generate 6-digit OTP
    │
    ▼
Hash with Argon2
    │
    ▼
Store in delivery_otps:
  - assignment_id, otp_hash, sent_to_phone
  - expires_at = NOW() + 10 minutes
  - max_attempts = 3
    │
    ▼
Send SMS to customer phone (async)
    │
    ▼
Delivery person CANNOT see OTP via API
    │
    ▼
Customer provides OTP to delivery person
    │
    ▼
Delivery person submits OTP via deliver API
    │
    ▼
Backend verifies hash, marks verified_at
    │
    ▼
Only then marks delivery complete
```

---

## 12. Returns & Refunds Workflow

### 12.1 Return Request (Customer)
```
POST /returns (within return_window_days of delivery)
    │
    ▼
Validate: order delivered, items eligible, within window
    │
    ▼
For each item:
  - Check order_item.returned_quantity < quantity
  - Check product.return_eligible
    │
    ▼
Create return record: status=requested
    │
    ▼
Create return_items
    │
    ▼
Update order: status=return_requested
    │
    ▼
Notify admin
```

### 12.2 Return Processing (Admin)
```
Admin reviews return:
  - Approve: status=return_approved, schedule pickup
  - Reject: status=return_rejected, with reason

On approve:
  - Create pickup assignment for delivery
  - Notify customer
  - Update order: status=return_approved

On pickup:
  - Delivery collects, marks picked_up
  - Update return: status=picked_up
  - Update order: status=return_picked_up

On inspection (warehouse):
  - If pass: restock_eligible=true
  - If fail: restock_eligible=false, document reason

On complete:
  - If restocked: restore inventory
  - Process refund
  - Update return: status=completed
  - Update order: status=returned
```

### 12.3 Refund Processing
```
POST /admin/refunds/{return_id}/process
    │
    ▼
Calculate refund amount (items * price - shipping if full return)
    │
    ▼
Create refund record: status=processing
    │
    ▼
For COD: refund via bank transfer (async)
For online: refund to original payment method
    │
    ▼
On gateway success:
  - Update refund: status=completed
  - Update payment: refunded_amount, status=partially_refunded/refunded
  - Create payment_transaction: type=refund
    │
    ▼
Notify customer
```

---

## 13. Reviews Workflow

### 13.1 Submit Review (Verified Purchase Only)
```
POST /products/{id}/reviews
    │
    ▼
Validate: user has delivered order with this product
    │
    ▼
Validate: no existing review for this order_item
    │
    ▼
Create review: is_verified_purchase=true, is_approved=false
    │
    ▼
Notify admin for moderation
```

### 13.2 Moderation (Admin)
```
Admin views pending reviews
    │
    ▼
Approve: is_approved=true, approved_at, approved_by
    │
    ▼
Recalculate product.rating, product.review_count (async)
    │
    ▼
Reject: delete or mark rejected
```

---

## 14. Admin Dashboard & Reports

### 14.1 KPIs (Real-time Queries)
```
Total Revenue: SUM(total_amount) FROM orders WHERE status NOT IN ('cancelled','returned')
Today's Revenue: Same with created_at >= today
Total Orders: COUNT(*) FROM orders WHERE deleted_at IS NULL
Pending Orders: COUNT(*) WHERE status IN ('pending','confirmed','processing','packed')
Delivered Orders: COUNT(*) WHERE status='delivered'
Total Customers: COUNT(*) FROM users WHERE role='customer' AND status='active'
Low Stock Products: COUNT(*) FROM inventory WHERE available_quantity <= reorder_point
Out of Stock: COUNT(*) WHERE available_quantity = 0
Pending Returns: COUNT(*) FROM returns WHERE status='requested'
Pending Refunds: COUNT(*) FROM refunds WHERE status IN ('pending','processing')
```

### 14.2 Sales Trends
```
Group by date (day/week/month):
  - Revenue, orders, avg order value
  - COD vs online split
  - New vs returning customers
```

### 14.3 Category/Brand Performance
```
Join orders → order_items → products → categories/brands
Aggregate: revenue, quantity, order count
```

### 14.4 Delivery Performance
```
Per delivery person:
  - Assigned, completed, failed, on-time rate
  - Average delivery time
  - Cash collected, settlements pending
```

---

## 15. Email Notification Workflow

### 15.1 Trigger Points & Templates
| Event | Template | Recipient | Timing |
|-------|----------|-----------|--------|
| Customer OTP | otp_login | Customer | Immediate |
| Welcome | welcome | New Customer | After first OTP verify |
| Order Confirmation | order_confirmation | Customer | After order placed |
| Order Cancelled | order_cancelled | Customer | On cancellation |
| Order Shipped | order_shipped | Customer | On status=shipped |
| Out for Delivery | out_for_delivery | Customer | On status=out_for_delivery |
| Delivery OTP | delivery_otp | Customer | On out_for_delivery |
| Delivered | order_delivered | Customer | On delivered |
| Invoice | invoice | Customer | On delivered |
| Return Requested | return_requested | Customer + Admin | On return request |
| Return Approved | return_approved | Customer | On approval |
| Return Rejected | return_rejected | Customer | On rejection |
| Refund Processed | refund_processed | Customer | On refund completion |
| Delivery Account Activation | delivery_activation | Delivery | On account creation |
| Password Reset | password_reset | Admin/Delivery | On request |
| Low Stock | low_stock | Admin | Daily check |

### 15.2 Email Delivery (Async via Celery)
```
Enqueue email task:
  - to, template_name, variables
  - priority: high (OTP), normal (others)
  - retry: exponential backoff (1m, 5m, 15m, 1h, 6h)
  - max retries: 5
  - Track in email_logs
```

---

## 16. Security & Rate Limiting

### 16.1 Rate Limits
| Endpoint | Limit | Window | Key |
|----------|-------|--------|-----|
| /auth/send-otp | 5 | 1 hour | email + IP |
| /auth/verify-otp | 10 | 5 min | challenge_id |
| /auth/*/login | 10 | 15 min | email + IP |
| /products (search) | 30 | 1 min | user/IP |
| /orders (create) | 20 | 1 hour | user |
| /uploads | 20 | 1 hour | user |

### 16.2 Security Headers
```
Strict-Transport-Security: max-age=31536000; includeSubDomains
X-Content-Type-Options: nosniff
X-Frame-Options: DENY
Content-Security-Policy: default-src 'self'
Referrer-Policy: strict-origin-when-cross-origin
Permissions-Policy: geolocation=(), microphone=()
```

### 16.3 Data Protection
- Passwords: Argon2id (memory=64MB, iterations=3, parallelism=4)
- OTPs: Argon2id hash, never logged
- JWT: RS256, short-lived access (15min), rotated refresh (30 days)
- PII encryption: Aadhaar, PAN, bank details (AES-256-GCM)
- Audit logs: All admin actions, sensitive data access

---

## 17. Concurrency Control

### 17.1 Inventory Reservations
- SELECT FOR UPDATE on inventory rows during reservation
- Reservation expiry (15 min) prevents deadlocks
- Optimistic locking with version column for high-contention updates

### 17.2 Order Creation
- Idempotency keys prevent duplicate orders
- SERIALIZABLE isolation for order creation transaction
- Row-level locks on inventory during checkout

### 17.3 Delivery Assignment
- Optimistic locking on delivery_assignments
- Status transitions validated in application + DB constraints

---

## 18. Background Jobs (Celery)

| Job | Schedule | Purpose |
|-----|----------|---------|
| send_email | On-demand | Email delivery with retries |
| release_expired_reservations | Every 5 min | Clean up abandoned cart/order reservations |
| send_delivery_otp | On status change | SMS OTP for delivery verification |
| low_stock_check | Daily 6 AM | Alert admins |
| update_product_ratings | On review approve | Recalculate aggregates |
| generate_daily_reports | Daily 1 AM | Refresh materialized views |
| cleanup_otp_challenges | Hourly | Delete expired challenges |
| cleanup_refresh_sessions | Daily | Delete revoked/expired sessions |
| process_refunds | On-demand | Gateway refund processing |
| cash_settlement_reminder | Weekly | Remind delivery persons |

---

*This document defines all business workflows with precise state transitions, validation rules, and integration points. Each workflow maps directly to API endpoints and database operations.*