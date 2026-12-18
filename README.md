# MotoParts Backend API (`bike-back`)

Production-ready FastAPI + PostgreSQL + Redis + Celery backend for the **MotoParts** motorcycle spare parts e-commerce platform.

## Features

- **Authentication & RBAC (3 Roles Only: `customer`, `admin`, `delivery`)**
  - Customer passwordless **Email OTP** login/auto-registration (6-digit HMAC-SHA256 hashed OTP, cooldown, attempt limits, rate limiting)
  - Staff/Delivery **Email + Password** login (Argon2id hashing, 5-attempt lockout)
  - **RS256 JWT** access tokens (15m) + rotated refresh token sessions (30d) with reuse detection
  - AES-256-GCM encryption for sensitive delivery partner KYC/bank fields
- **Catalog, Motorcycle Hierarchy & Fitment**
  - Brand → Model → Year → Variant hierarchy
  - Customer **My Garage** + primary bike fitment filtering + compatibility verification
  - Full-featured product filtering, sorting, search autocomplete, and Redis caching
- **Inventory, Cart, Checkout & Orders**
  - Row-locked (`SELECT ... FOR UPDATE`) stock reservations & release/fulfillment audit trail
  - Anonymous (`X-Session-Id`) + authenticated cart merging, saved-for-later, wishlists, and coupon engine
  - Server-side pricing (18% GST, shipping thresholds, coupons)
  - **Idempotent order placement** (`Idempotency-Key`), strict order state machine, and **ReportLab GST PDF invoices**
- **COD Payments, Delivery OTP & Returns/Refunds**
  - Delivery assignment, pickup, out-for-delivery (generates customer-only Delivery OTP), proof upload, failure/reschedule, and COD collection
  - Return requests (within return window), admin approve/reject/pickup, inventory restoration, and duplicate-safe refund processing
- **Admin Dashboard, Operations & Content**
  - KPI dashboard, sales/order/product/customer/inventory/delivery/financial reports
  - Full CRUD for products (+ CSV import/export), categories, brands, bikes, compatibility, coupons, banners, shipping zones, serviceable postcodes, warehouses, suppliers, CMS pages, contact inquiries, store settings, and audit logs

## Quick Start (Local Development)

```powershell
# 1. Activate virtual environment
.\.venv\Scripts\Activate.ps1

# 2. Configure .env (already configured for local Postgres on 5433 & Redis on 6379)
# 3. Apply database migrations
alembic upgrade head

# 4. Seed catalog, bikes, coupons, warehouses, suppliers, CMS pages, and demo accounts
python -m scripts.seed

# 5. Start API server
uvicorn app.main:app --reload --port 8000
```

Interactive Swagger docs: `http://localhost:8000/docs`  
Health probes: `/health/live`, `/health/ready`, `/health`

## Running Background Workers

```powershell
celery -A app.workers.celery_app worker --loglevel=info
celery -A app.workers.celery_app beat --loglevel=info
```

## Running Tests

```powershell
pytest -v --cov=app
```
