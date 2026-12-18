# Frontend Analysis Document

## Project Overview
**MotoParts Web** - A motorcycle spare parts e-commerce application built with Next.js 14, TypeScript, Tailwind CSS, and Zustand for state management.

**Frontend Location:** `D:\bike\motoparts-web`

---

## 1. Frontend Routes & Pages Analysis

### Public Routes (No Authentication Required)
| Route | Component | Description |
|-------|-----------|-------------|
| `/` | `page.tsx` + `HomeClient.tsx` | Homepage with hero, featured products, categories, brands |
| `/shop` | `page.tsx` + `ProductCatalogClient.tsx` | Product listing with filters, sorting, pagination |
| `/products/[slug]` | `page.tsx` | Product detail page with compatibility checker, specs, reviews |
| `/categories` | `page.tsx` | Category listing page |
| `/categories/[slug]` | `page.tsx` | Category-specific product listing |
| `/brands` | `page.tsx` | Brand listing page |
| `/brands/[slug]` | `page.tsx` | Brand-specific product listing |
| `/shop-by-bike` | `page.tsx` | Bike selector for compatibility filtering |
| `/parts-explorer` | `page.tsx` | Advanced parts search |
| `/search` | `page.tsx` | Search results page |
| `/offers` | `page.tsx` | Promotional offers/coupons page |
| `/about` | `page.tsx` | About us page |
| `/contact` | `page.tsx` | Contact form page |
| `/support` | `page.tsx` | Customer support page |
| `/login` | `page.tsx` | Customer login (Email OTP) |
| `/register` | `page.tsx` | Customer registration |
| `/forgot-password` | `page.tsx` | Password reset request (admin/delivery) |

### Customer Protected Routes (Authentication Required)
| Route | Component | Description |
|-------|-----------|-------------|
| `/account` | `page.tsx` | Customer dashboard with order summary, addresses, garage, wishlist |
| `/account/orders` | `page.tsx` | Order history with filters and search |
| `/account/orders/[id]` | `page.tsx` | Order detail with timeline, items, payment summary |
| `/account/addresses` | `page.tsx` | Address management (CRUD, default selection) |
| `/account/returns` | `page.tsx` | Returns & refunds tracking |
| `/garage` | `page.tsx` | My Garage - motorcycle management with compatibility |
| `/wishlist` | `page.tsx` | Wishlist management |
| `/cart` | `page.tsx` | Shopping cart with quantity, coupons, saved for later |
| `/checkout` | `page.tsx` | Multi-step checkout (contact, address, delivery, payment, review) |
| `/order-confirmation` | `page.tsx` | Order confirmation page |

### Admin Protected Routes (Admin Role Required)
| Route | Component | Description |
|-------|-----------|-------------|
| `/admin` | `page.tsx` | Admin dashboard with KPIs, revenue chart, recent orders |
| `/admin/products` | `page.tsx` | Product CRUD management |
| `/admin/categories` | `page.tsx` | Category CRUD management |
| `/admin/brands` | `page.tsx` | Brand CRUD management |
| `/admin/motorcycles` | `page.tsx` | Motorcycle (bike brand/model/year/variant) management |
| `/admin/compatibility` | `page.tsx` | Product-bike compatibility management |
| `/admin/inventory` | `page.tsx` | Inventory management (stock levels, adjustments) |
| `/admin/orders` | `page.tsx` | Order management (view, status updates) |
| `/admin/customers` | `page.tsx` | Customer management |
| `/admin/delivery` | `page.tsx` | Delivery personnel management |
| `/admin/returns` | `page.tsx` | Returns management |
| `/admin/coupons` | `page.tsx` | Coupon management |
| `/admin/banners` | `page.tsx` | Promotional banner management |
| `/admin/reviews` | `page.tsx` | Product review moderation |
| `/admin/shipping` | `page.tsx` | Shipping zones and rates |
| `/admin/settings` | `page.tsx` | Store settings |
| `/admin/reports` | `page.tsx` | Analytics and reports |
| `/admin/warehouses` | `page.tsx` | Warehouse management |
| `/admin/suppliers` | `page.tsx` | Supplier management |
| `/admin/roles` | `page.tsx` | Role management (should only be 3 roles) |
| `/admin/content` | `page.tsx` | Content management |

### Delivery Protected Routes (Delivery Role Required)
*Not explicitly implemented in frontend but required based on requirements*

---

## 2. Component Analysis

### Layout Components
| Component | File | Purpose |
|-----------|------|---------|
| `StorefrontShell` | `components/layout/StorefrontShell.tsx` | Main customer layout with header, footer |
| `AdminShell` | `components/admin/AdminShell.tsx` | Admin layout with sidebar navigation |
| `Header` | `components/layout/Header.tsx` | Customer header with search, cart, account, garage |
| `Footer` | `components/layout/Footer.tsx` | Site footer |
| `MobileBottomNav` | `components/layout/MobileBottomNav.tsx` | Mobile navigation |

### Product Components
| Component | File | Purpose |
|-----------|------|---------|
| `ProductCatalogClient` | `components/product/ProductCatalogClient.tsx` | Product listing with filters, sorting, pagination |
| `ProductCard` | `components/product/ProductCard.tsx` | Product display card (grid/list) |
| `CategoryCard` | `components/product/CategoryCard.tsx` | Category display card |
| `BikeSelector` | `components/product/BikeSelector.tsx` | Interactive bike brand/model/year/variant selector |
| `QuickViewModal` | `components/product/QuickViewModal.tsx` | Quick product preview modal |
| `CompatibilityIndicator` | `components/ui/CompatibilityIndicator.tsx` | Visual compatibility status indicator |

### Cart & Checkout Components
| Component | File | Purpose |
|-----------|------|---------|
| `CartDrawer` | `components/cart/CartDrawer.tsx` | Slide-out cart drawer |
| `QuantitySelector` | `components/ui/QuantitySelector.tsx` | Quantity input with +/- buttons |
| `PriceDisplay` | `components/ui/PriceDisplay.tsx` | Formatted price with discount |
| `RatingDisplay` | `components/ui/RatingDisplay.tsx` | Star rating display |
| `Pagination` | `components/ui/Pagination.tsx` | Pagination controls |
| `Breadcrumb` | `components/ui/Breadcrumb.tsx` | Navigation breadcrumbs |

### Admin Components
| Component | File | Purpose |
|-----------|------|---------|
| `AdminCrudTable` | `components/admin/AdminCrudTable.tsx` | Generic CRUD table with search, pagination, actions |
| `AdminShell` | `components/admin/AdminShell.tsx` | Admin layout with sidebar |

---

## 3. State Management (Zustand Stores)

### `useAuthStore` (`store/useAuthStore.ts`)
- **User Profile**: id, name, email, phone, role ('customer' | 'admin')
- **Addresses**: Array of Address objects
- **Orders**: Array of Order objects
- **Actions**: login, logout, loginAdmin, logoutAdmin, addAddress, removeAddress, setDefaultAddress, placeOrder

### `useCartStore` (`store/useCartStore.ts`)
- **Items**: Array of CartItem (product, quantity)
- **SavedForLater**: Array of Product
- **CouponCode**: Applied coupon code
- **Actions**: addItem, removeItem, updateQuantity, saveForLater, moveToCart, applyCoupon, removeCoupon, clearCart, getTotals
- **Calculations**: subtotal, discount, shipping, tax (18% GST), total

### `useWishlistStore` (`store/useWishlistStore.ts`)
- **ProductIds**: Array of product IDs
- **Actions**: toggleWishlist, isWishlisted, clearWishlist

### `useGarageStore` (`store/useGarageStore.ts`)
- **Bikes**: Array of SavedBike (brand, model, year, variant, isPrimary)
- **Actions**: addBike, removeBike, setPrimaryBike, getPrimaryBike

### `useSearchStore` (`store/useSearchStore.ts`)
- **RecentSearches**: Array of search queries
- **RecentlyViewedIds**: Array of product IDs
- **DeliveryLocation**: City name
- **DeliveryPincode**: PIN code
- **Actions**: addRecentSearch, clearRecentSearches, addRecentlyViewed, setDeliveryLocation

---

## 4. TypeScript Interfaces (from `types/index.ts`)

### Core Entities
- **BikeBrand, BikeModel, BikeYear, BikeVariant** - Motorcycle hierarchy
- **SavedBike** - Customer's saved motorcycle with primary flag
- **Category** - Nested categories with product count
- **Brand** - Part brands (OEM/Aftermarket)
- **Product** - Complete product with compatibility, specs, pricing
- **CompatibleBike** - Product-bike compatibility mapping
- **ProductReview** - Customer reviews with verified purchase
- **CartItem** - Cart item with product snapshot
- **Address** - Customer delivery address
- **Order** - Complete order with items, addresses, timeline, payment
- **OrderItem** - Order line item with price snapshot
- **OrderStatus** - Enum: pending, confirmed, processing, shipped, out_for_delivery, delivered, cancelled, returned
- **PaymentMethod** - Enum: upi, card, netbanking, cod
- **PaymentStatus** - Enum: pending, paid, failed, refunded
- **OrderTimelineEvent** - Order status history
- **Coupon** - Discount coupons with usage tracking
- **WishlistItem** - Wishlist entry
- **Notification** - User notifications
- **User** - Aggregated user profile

### Filter & Search
- **FilterState** - Comprehensive filter options (brands, models, years, categories, price, OEM, availability, rating, discount, warranty)
- **SortOption** - Sort configuration
- **PaginationState** - Pagination metadata
- **SearchSuggestion** - Autocomplete suggestions

### Admin
- **AdminKPI** - Dashboard KPI cards
- **ChartData** - Chart data points
- **TableColumn** - Generic table column definition
- **SelectOption** - Dropdown options

---

## 5. Mock Data Analysis (from `data/` folder)

### Products (`data/products.ts`)
- **52+ products** across 16 categories
- Fields: id, sku, name, descriptions, brand, category, images, pricing (price, originalPrice, discount), stock, isOEM, oemPartNumber, specifications, compatibleBikes, tags, rating, reviewCount, flags (isNew, isFeatured, isBestSeller), warrantyMonths, timestamps
- **Bike Compatibility**: Each product linked to specific bike brand/model/year/variant with compatibility status

### Categories (`data/categories.ts`)
- **23 categories** including nested structure
- Fields: id, name, slug, description, image, icon, parentId, subcategories, productCount

### Brands (`data/brands.ts`)
- **15 part brands** with OEM/Aftermarket classification
- Fields: id, name, logo, description, isOEM, productCount

### Bikes (`data/bikes.ts`)
- **14 bike brands**, each with models, years, variants
- Complete hierarchy: Brand → Model → Year → Variant (with engine, CC)

### Admin Data (`data/admin.ts`)
- **20 mock customers** with orders, spending, status
- **30 mock orders** with items, addresses, timeline, payment
- **10 mock suppliers** with lead times, ratings
- **4 mock warehouses** with capacity, SKUs
- **3 mock coupons** with usage limits
- **4 mock reviews** with verified purchase
- **Sales analytics** (6 months)

---

## 6. Key User Workflows Identified

### Customer Workflows
1. **Browse & Search**: Home → Shop/Category/Brand → Filters → Product Detail
2. **Bike Compatibility**: Garage → Add Bike → Shop by Bike → Filtered Products
3. **Cart Management**: Add to Cart → Cart Drawer → Cart Page → Update/QTY → Coupon
4. **Checkout**: Contact → Address → Delivery Method → Payment (UPI/Card/NetBanking/COD) → Review → Place Order
5. **Order Tracking**: Account → Orders → Order Detail → Timeline
6. **Address Management**: Account → Addresses → CRUD + Default
7. **Wishlist**: Product → Heart Icon → Wishlist Page → Move to Cart
8. **Garage**: Add/Remove/Set Primary Bike → View Compatible Parts
9. **Returns**: Account → Returns → Request Return (within window)
10. **Authentication**: Email OTP Login/Register (no passwords)

### Admin Workflows
1. **Dashboard**: KPIs, Revenue Chart, Recent Orders
2. **Product Management**: CRUD products with full details
3. **Category Management**: CRUD categories (nested)
4. **Brand Management**: CRUD brands (OEM/Aftermarket)
5. **Motorcycle Management**: CRUD bike hierarchy
6. **Compatibility Management**: Link products to bikes
7. **Inventory Management**: Stock levels, adjustments, low stock alerts
8. **Order Management**: View, update status, assign delivery
9. **Customer Management**: View, block/unblock
10. **Delivery Management**: Create delivery accounts, assign orders
11. **Returns Management**: Approve/reject returns, schedule pickups
12. **Coupon Management**: CRUD coupons with rules
13. **Banner Management**: CRUD promotional banners
14. **Review Moderation**: Approve/reject reviews
15. **Shipping Management**: Zones, rates, serviceability
16. **Reports**: Sales, revenue, orders, customers analytics
17. **Warehouse/Supplier Management**

### Delivery Workflows (Required but not in frontend)
1. **Login**: Email + Password
2. **Dashboard**: Assigned orders, stats
3. **Order Details**: Customer info, address, items, COD amount
4. **Pickup Confirmation**: Mark picked up from warehouse
5. **Out for Delivery**: Update status
6. **COD Collection**: Collect cash, confirm
7. **Delivery OTP**: Verify customer OTP
8. **Proof of Delivery**: Upload photo/signature
9. **Failed Delivery**: Report reason, reschedule
10. **Return Pickup**: Collect returns
11. **Cash Settlement**: Submit collected cash, view history

---

## 7. API Requirements Derived from Frontend

### Authentication APIs
- `POST /api/v1/auth/send-otp` - Send OTP to customer email
- `POST /api/v1/auth/verify-otp` - Verify OTP and login/register
- `POST /api/v1/auth/resend-otp` - Resend OTP
- `POST /api/v1/auth/admin/login` - Admin email/password login
- `POST /api/v1/auth/delivery/login` - Delivery email/password login
- `POST /api/v1/auth/refresh` - Refresh access token
- `POST /api/v1/auth/logout` - Logout (revoke refresh token)
- `POST /api/v1/auth/logout-all` - Logout all sessions
- `GET /api/v1/auth/me` - Get current user profile
- `GET /api/v1/auth/sessions` - List active sessions
- `DELETE /api/v1/auth/sessions/{id}` - Revoke session
- `POST /api/v1/auth/forgot-password` - Request password reset (admin/delivery)
- `POST /api/v1/auth/reset-password` - Reset password with token
- `PATCH /api/v1/auth/change-password` - Change password (authenticated)

### Customer Profile APIs
- `GET /api/v1/customers/me` - Get profile
- `PATCH /api/v1/customers/me` - Update profile
- `GET /api/v1/customers/me/addresses` - List addresses
- `POST /api/v1/customers/me/addresses` - Add address
- `PATCH /api/v1/customers/me/addresses/{id}` - Update address
- `DELETE /api/v1/customers/me/addresses/{id}` - Delete address
- `PATCH /api/v1/customers/me/addresses/{id}/default` - Set default

### Product & Catalog APIs
- `GET /api/v1/products` - List products (filters, sorting, pagination, search)
- `GET /api/v1/products/{id}` - Get product detail
- `GET /api/v1/products/slug/{slug}` - Get product by slug
- `GET /api/v1/products/featured` - Featured products
- `GET /api/v1/products/best-sellers` - Best selling products
- `GET /api/v1/products/new-arrivals` - New products
- `GET /api/v1/products/related/{id}` - Related products
- `GET /api/v1/categories` - List categories (tree)
- `GET /api/v1/categories/{id}` - Category detail
- `GET /api/v1/categories/{id}/products` - Products in category
- `GET /api/v1/brands` - List brands
- `GET /api/v1/brands/{id}` - Brand detail
- `GET /api/v1/brands/{id}/products` - Products by brand
- `GET /api/v1/bike-brands` - List bike brands
- `GET /api/v1/bike-brands/{id}/models` - Models for brand
- `GET /api/v1/bike-models/{id}/years` - Years for model
- `GET /api/v1/bike-years/{id}/variants` - Variants for year
- `GET /api/v1/compatibility/check` - Check product-bike compatibility
- `GET /api/v1/search/suggestions` - Search autocomplete

### Cart APIs
- `GET /api/v1/cart` - Get cart
- `POST /api/v1/cart/items` - Add item to cart
- `PATCH /api/v1/cart/items/{productId}` - Update quantity
- `DELETE /api/v1/cart/items/{productId}` - Remove item
- `DELETE /api/v1/cart` - Clear cart
- `POST /api/v1/cart/coupon` - Apply coupon
- `DELETE /api/v1/cart/coupon` - Remove coupon

### Wishlist APIs
- `GET /api/v1/wishlist` - Get wishlist
- `POST /api/v1/wishlist/items` - Add to wishlist
- `DELETE /api/v1/wishlist/items/{productId}` - Remove from wishlist
- `POST /api/v1/wishlist/items/{productId}/move-to-cart` - Move to cart

### Garage APIs
- `GET /api/v1/garage` - List saved bikes
- `POST /api/v1/garage` - Add bike
- `DELETE /api/v1/garage/{id}` - Remove bike
- `PATCH /api/v1/garage/{id}/primary` - Set primary
- `GET /api/v1/garage/compatible-parts` - Get compatible parts for primary bike

### Checkout & Order APIs
- `POST /api/v1/checkout/validate` - Validate checkout (address, stock, pricing)
- `POST /api/v1/checkout/calculate` - Calculate totals (shipping, tax, discount)
- `POST /api/v1/orders` - Create order (with idempotency key)
- `GET /api/v1/orders` - List customer orders (filters, pagination)
- `GET /api/v1/orders/{id}` - Get order detail
- `GET /api/v1/orders/{id}/invoice` - Download invoice
- `POST /api/v1/orders/{id}/cancel` - Cancel order (if eligible)
- `GET /api/v1/orders/{id}/tracking` - Get tracking info

### Payment APIs
- `POST /api/v1/payments/cod/initiate` - Initiate COD order
- `GET /api/v1/payments/{orderId}` - Get payment status
- `POST /api/v1/payments/{orderId}/cod/confirm` - Confirm COD collection (delivery)
- `GET /api/v1/payments/history` - Payment history

### Delivery APIs
- `GET /api/v1/delivery/assigned-orders` - List assigned orders
- `GET /api/v1/delivery/orders/{id}` - Get delivery order detail
- `POST /api/v1/delivery/orders/{id}/pickup` - Confirm pickup
- `POST /api/v1/delivery/orders/{id}/out-for-delivery` - Mark out for delivery
- `POST /api/v1/delivery/orders/{id}/deliver` - Complete delivery (with OTP)
- `POST /api/v1/delivery/orders/{id}/failed` - Report failed delivery
- `POST /api/v1/delivery/orders/{id}/proof` - Upload delivery proof
- `GET /api/v1/delivery/history` - Delivery history
- `GET /api/v1/delivery/settlements` - Cash settlements

### Returns & Refunds APIs
- `POST /api/v1/returns` - Request return
- `GET /api/v1/returns` - List returns
- `GET /api/v1/returns/{id}` - Get return detail
- `POST /api/v1/returns/{id}/approve` - Approve return (admin)
- `POST /api/v1/returns/{id}/reject` - Reject return (admin)
- `POST /api/v1/returns/{id}/pickup` - Schedule pickup (admin)
- `POST /api/v1/refunds/{returnId}/process` - Process refund

### Reviews APIs
- `GET /api/v1/products/{id}/reviews` - List reviews
- `POST /api/v1/products/{id}/reviews` - Submit review (verified purchase)
- `PATCH /api/v1/reviews/{id}` - Update review
- `DELETE /api/v1/reviews/{id}` - Delete review

### Notifications APIs
- `GET /api/v1/notifications` - List notifications
- `PATCH /api/v1/notifications/{id}/read` - Mark as read
- `PATCH /api/v1/notifications/read-all` - Mark all as read

### Admin APIs (Extended)
- `GET /api/v1/admin/dashboard` - Dashboard KPIs and charts
- `GET /api/v1/admin/reports/sales` - Sales reports
- `GET /api/v1/admin/reports/inventory` - Inventory reports
- `GET /api/v1/admin/reports/customers` - Customer reports
- `GET /api/v1/admin/audit-logs` - Audit logs
- `GET /api/v1/admin/settings` - Get settings
- `PATCH /api/v1/admin/settings` - Update settings

### File Upload APIs
- `POST /api/v1/uploads/image` - Upload product/category/banner images
- `POST /api/v1/uploads/document` - Upload documents (invoices, proofs)

---

## 8. Business Rules Identified

### Pricing & Calculations
- All prices in INR (Indian Rupees)
- GST: 18% on (subtotal - discount)
- Shipping: FREE on orders ≥ ₹1,999; ₹99 standard; ₹149 express (when not free)
- Coupon types: Percentage (with max discount cap) or Fixed amount
- Minimum order amounts for coupons
- Never trust frontend prices - recalculate server-side

### Inventory Rules
- Stock validation on add to cart and checkout
- Reserve inventory on order creation
- Release reservation on order expiry/cancellation
- Restore inventory on approved returns (after inspection)
- Prevent negative stock and overselling
- Track: available, reserved, sold, damaged, returned

### Order State Machine
```
PENDING → CONFIRMED → PROCESSING → PACKED → READY_FOR_PICKUP → ASSIGNED → PICKED_UP → OUT_FOR_DELIVERY → DELIVERED
                    ↓                                                    ↓
               CANCELLED                                           DELIVERY_FAILED → RESCHEDULED
                    ↓                                                    ↓
               RETURN_REQUESTED → RETURN_APPROVED → RETURN_PICKED_UP → RETURNED
                                          ↓
                                     RETURN_REJECTED
```

### Customer Authentication (Email OTP Only)
- 6-digit numeric OTP
- 5-minute expiration
- 60-second resend cooldown
- Max 5 verification attempts per challenge
- Single-use OTP
- Invalidate previous OTP on resend
- Store only keyed hash of OTP
- Rate limiting by email and IP
- Prevent account enumeration
- Auto-create customer on first successful OTP verification

### Role-Based Access Control
- **CUSTOMER**: Own profile, addresses, cart, wishlist, orders, garage, reviews
- **ADMIN**: Full management (products, orders, customers, delivery, inventory, settings, reports)
- **DELIVERY**: Assigned orders only, delivery workflow, cash settlement
- No other roles allowed

### Compatibility Rules
- Product ↔ Bike (Brand/Model/Year/Variant) many-to-many
- Compatibility status: confirmed, unverified, incompatible
- Support universal-fit products
- Support OEM part number search
- Support manufacturing year ranges

---

## 9. Database Design Requirements

Based on the frontend types and workflows, the following tables are required:

### Core Tables
1. **users** - Unified users table (customers, admins, delivery)
2. **customer_profiles** - Customer-specific profile data
3. **delivery_profiles** - Delivery personnel data
4. **addresses** - Customer addresses
5. **otp_challenges** - OTP verification challenges
6. **refresh_sessions** - JWT refresh token sessions
7. **password_reset_tokens** - Password reset tokens (admin/delivery)

### Catalog Tables
8. **categories** - Product categories (self-referencing for hierarchy)
9. **brands** - Part brands
10. **bike_brands** - Motorcycle brands
11. **bike_models** - Motorcycle models
12. **bike_variants** - Motorcycle variants with year, engine, CC
13. **customer_bikes** - Customer's saved bikes (garage)
14. **products** - Products with full details
15. **product_variants** - Product variants (if needed)
16. **product_images** - Product images
17. **product_specifications** - Key-value specifications
18. **product_compatibilities** - Product ↔ Bike variant mapping

### Inventory Tables
19. **inventory** - Stock levels per product/variant
20. **inventory_transactions** - Audit trail of stock changes
21. **inventory_reservations** - Temporary reservations for orders

### Cart & Wishlist Tables
22. **carts** - Customer carts
23. **cart_items** - Cart line items
24. **wishlists** - Customer wishlists
25. **wishlist_items** - Wishlist entries

### Order Tables
26. **coupons** - Coupon definitions
27. **coupon_usages** - Coupon usage tracking
28. **orders** - Orders with snapshots
29. **order_items** - Order line items with price snapshots
30. **order_addresses** - Shipping/billing address snapshots
31. **order_status_history** - Order timeline events

### Payment Tables
32. **payments** - Payment records
33. **payment_transactions** - Payment transaction log

### Delivery Tables
34. **delivery_assignments** - Order ↔ Delivery person assignments
35. **delivery_attempts** - Delivery attempt history
36. **delivery_otps** - Delivery verification OTPs
37. **delivery_proofs** - Delivery proof uploads
38. **cash_settlements** - Delivery cash settlements
39. **cash_settlement_items** - Settlement line items

### Returns & Refunds Tables
40. **returns** - Return requests
41. **return_items** - Return line items
42. **refunds** - Refund records

### Reviews Tables
43. **reviews** - Product reviews
44. **review_images** - Review images

### Content & Settings Tables
45. **banners** - Promotional banners
46. **notifications** - User notifications
47. **email_logs** - Email delivery logs
48. **shipping_zones** - Shipping zones
49. **serviceable_postcodes** - Serviceable PIN codes
50. **tax_settings** - Tax configuration
51. **store_settings** - Store configuration
52. **business_info** - Business information
53. **invoice_settings** - Invoice configuration
54. **audit_logs** - System audit logs
55. **idempotency_keys** - Idempotency for order creation
56. **outbox_events** - Event outbox for reliable messaging

---

## 10. Implementation Priority

Based on the frontend dependencies, implementation should follow this order:

1. **Foundation**: Config, Database, Auth (OTP, JWT, Roles)
2. **Customer**: Profile, Addresses, Authentication
3. **Catalog**: Bikes, Categories, Brands, Products, Compatibility
4. **Inventory**: Stock management, reservations
5. **Cart & Wishlist**: Session/cart management
6. **Checkout & Orders**: Order creation, state machine
7. **Payments**: COD workflow
8. **Delivery**: Assignment, workflow, OTP, settlements
9. **Returns & Refunds**: Eligibility, processing
10. **Reviews**: Verified purchase reviews
11. **Admin**: Dashboard, reports, management APIs
12. **Notifications & Emails**: Templates, background workers
13. **File Uploads**: S3/local storage
14. **Testing & Documentation**: Unit, integration, e2e tests

---

## 11. External Dependencies Required

1. **PostgreSQL** - Primary database
2. **Redis** - Caching, sessions, rate limiting, Celery broker
3. **SMTP Server** - Email delivery (SendGrid, AWS SES, or self-hosted)
4. **S3-Compatible Storage** - File uploads (AWS S3, MinIO, Cloudflare R2)
5. **Docker** - Containerization

---

## 12. Configuration Requirements

Environment variables needed (see `.env.example`):
- Database URLs (main + test)
- Redis URL
- JWT secrets and expiration
- OTP settings (secret, expiry, cooldown, attempts)
- SMTP credentials
- Celery broker/result backend
- Storage backend config
- CORS origins, allowed hosts
- Currency, timezone, logging level

---

*This analysis is based on a comprehensive review of all frontend pages, components, stores, types, and mock data. The backend must implement all APIs and business logic to support these frontend features.*