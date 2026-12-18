"""
Application constants and default values.
"""
from decimal import Decimal


# -----------------------------------------------------------------------------
# Pagination
# -----------------------------------------------------------------------------
DEFAULT_PAGE = 1
DEFAULT_LIMIT = 20
MAX_LIMIT = 100

# -----------------------------------------------------------------------------
# Currency & Money
# -----------------------------------------------------------------------------
DEFAULT_CURRENCY = "INR"
CURRENCY_DECIMAL_PLACES = 2
MONEY_QUANTIZE = Decimal("0.01")

# -----------------------------------------------------------------------------
# Tax
# -----------------------------------------------------------------------------
DEFAULT_GST_RATE = Decimal("18.00")
GST_RATE_MAX = Decimal("100.00")

# -----------------------------------------------------------------------------
# Shipping
# -----------------------------------------------------------------------------
FREE_SHIPPING_THRESHOLD = Decimal("1999.00")
STANDARD_SHIPPING_COST = Decimal("99.00")
EXPRESS_SHIPPING_COST = Decimal("149.00")

# -----------------------------------------------------------------------------
# Order
# -----------------------------------------------------------------------------
ORDER_NUMBER_PREFIX = "ORD"
ORDER_NUMBER_FORMAT = "{prefix}-{year}-{seq:04d}"
RETURN_WINDOW_DAYS = 10
IDEMPOTENCY_KEY_EXPIRE_HOURS = 24

# -----------------------------------------------------------------------------
# Inventory
# -----------------------------------------------------------------------------
DEFAULT_MIN_STOCK_LEVEL = 5
DEFAULT_REORDER_POINT = 10
DEFAULT_REORDER_QUANTITY = 50
RESERVATION_EXPIRY_MINUTES = 15

# -----------------------------------------------------------------------------
# OTP
# -----------------------------------------------------------------------------
OTP_LENGTH = 6
OTP_EXPIRE_SECONDS = 300  # 5 minutes
OTP_RESEND_SECONDS = 60   # 1 minute
OTP_MAX_ATTEMPTS = 5
OTP_RATE_LIMIT_PER_EMAIL_PER_HOUR = 5
OTP_RATE_LIMIT_PER_IP_PER_HOUR = 10

# -----------------------------------------------------------------------------
# JWT
# -----------------------------------------------------------------------------
ACCESS_TOKEN_EXPIRE_MINUTES = 15
REFRESH_TOKEN_EXPIRE_DAYS = 30
REFRESH_TOKEN_ROTATION = True
REFRESH_TOKEN_REUSE_DETECTION = True

# -----------------------------------------------------------------------------
# Password
# -----------------------------------------------------------------------------
PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 128
PASSWORD_REQUIRE_UPPERCASE = True
PASSWORD_REQUIRE_LOWERCASE = True
PASSWORD_REQUIRE_DIGIT = True
PASSWORD_REQUIRE_SPECIAL = True

# -----------------------------------------------------------------------------
# File Upload
# -----------------------------------------------------------------------------
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
ALLOWED_DOCUMENT_TYPES = {"application/pdf", "image/jpeg", "image/png"}
ALLOWED_MIME_TYPES = ALLOWED_IMAGE_TYPES | ALLOWED_DOCUMENT_TYPES

# Image processing
MAX_IMAGE_DIMENSION = 4096
THUMBNAIL_SIZES = {
    "small": (150, 150),
    "medium": (300, 300),
    "large": (800, 800),
}

# -----------------------------------------------------------------------------
# Rate Limiting
# -----------------------------------------------------------------------------
RATE_LIMIT_WINDOW_SECONDS = 60
RATE_LIMIT_AUTH_SEND_OTP = 5
RATE_LIMIT_AUTH_VERIFY_OTP = 10
RATE_LIMIT_AUTH_LOGIN = 10
RATE_LIMIT_API_GENERAL = 100
RATE_LIMIT_API_SEARCH = 30
RATE_LIMIT_UPLOAD = 20

# -----------------------------------------------------------------------------
# Cache TTL (seconds)
# -----------------------------------------------------------------------------
CACHE_TTL_PRODUCT_LIST = 300      # 5 minutes
CACHE_TTL_PRODUCT_DETAIL = 600    # 10 minutes
CACHE_TTL_CATEGORY_TREE = 3600    # 1 hour
CACHE_TTL_BRAND_LIST = 3600       # 1 hour
CACHE_TTL_BIKE_HIERARCHY = 3600   # 1 hour
CACHE_TTL_SEARCH_SUGGESTIONS = 300  # 5 minutes
CACHE_TTL_SHIPPING_ZONES = 3600   # 1 hour
CACHE_TTL_DASHBOARD_KPIS = 60     # 1 minute

# -----------------------------------------------------------------------------
# Email
# -----------------------------------------------------------------------------
EMAIL_QUEUE_MAX_RETRIES = 5
EMAIL_QUEUE_BASE_DELAY = 60  # seconds
EMAIL_QUEUE_MAX_DELAY = 3600  # 1 hour

# -----------------------------------------------------------------------------
# Celery
# -----------------------------------------------------------------------------
CELERY_TASK_TIME_LIMIT = 300  # 5 minutes
CELERY_WORKER_PREFETCH_MULTIPLIER = 4
CELERY_WORKER_MAX_TASKS_PER_CHILD = 1000

# -----------------------------------------------------------------------------
# Database
# -----------------------------------------------------------------------------
DB_POOL_SIZE = 20
DB_MAX_OVERFLOW = 10
DB_POOL_TIMEOUT = 30
DB_POOL_RECYCLE = 3600

# -----------------------------------------------------------------------------
# Redis
# -----------------------------------------------------------------------------
REDIS_MAX_CONNECTIONS = 50
REDIS_SOCKET_TIMEOUT = 5
REDIS_SOCKET_CONNECT_TIMEOUT = 5

# -----------------------------------------------------------------------------
# Health Checks
# -----------------------------------------------------------------------------
HEALTH_CHECK_DB_TIMEOUT = 5
HEALTH_CHECK_REDIS_TIMEOUT = 3
HEALTH_CHECK_STORAGE_TIMEOUT = 3

# -----------------------------------------------------------------------------
# Search
# -----------------------------------------------------------------------------
SEARCH_MIN_QUERY_LENGTH = 2
SEARCH_MAX_SUGGESTIONS = 10
SEARCH_MAX_RESULTS = 1000

# -----------------------------------------------------------------------------
# Default Values
# -----------------------------------------------------------------------------
DEFAULT_PRODUCT_WARRANTY_MONTHS = 0
DEFAULT_PRODUCT_RETURN_WINDOW_DAYS = 10
DEFAULT_PRODUCT_TAX_RATE = Decimal("18.00")
DEFAULT_PRODUCT_IS_ACTIVE = True
DEFAULT_PRODUCT_IS_FEATURED = False
DEFAULT_PRODUCT_IS_BEST_SELLER = False
DEFAULT_PRODUCT_IS_NEW = False

DEFAULT_CATEGORY_IS_ACTIVE = True
DEFAULT_BRAND_IS_ACTIVE = True
DEFAULT_BIKE_BRAND_IS_ACTIVE = True
DEFAULT_BIKE_MODEL_IS_ACTIVE = True
DEFAULT_BIKE_VARIANT_IS_ACTIVE = True

DEFAULT_COUPON_IS_ACTIVE = True
DEFAULT_COUPON_USAGE_LIMIT = None  # Unlimited
DEFAULT_COUPON_PER_USER_LIMIT = 1

DEFAULT_BANNER_IS_ACTIVE = True

DEFAULT_ADDRESS_TYPE = "home"
DEFAULT_ADDRESS_COUNTRY = "India"

DEFAULT_USER_STATUS = "active"
DEFAULT_USER_ROLE = "customer"

# -----------------------------------------------------------------------------
# Regex Patterns
# -----------------------------------------------------------------------------
import re

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")
PHONE_REGEX = re.compile(r"^\+91\s?\d{10}$|^\+91\s?\d{5}\s?\d{5}$")
PINCODE_REGEX = re.compile(r"^\d{6}$")
SKU_REGEX = re.compile(r"^[A-Z0-9-]{3,50}$")
SLUG_REGEX = re.compile(r"^[a-z0-9-]{1,255}$")
ORDER_NUMBER_REGEX = re.compile(r"^ORD-\d{4}-\d{4}$")
RETURN_NUMBER_REGEX = re.compile(r"^RET-\d{4}-\d{4}$")
SETTLEMENT_NUMBER_REGEX = re.compile(r"^SET-\d{4}-\d{4}$")
REFUND_NUMBER_REGEX = re.compile(r"^REF-\d{4}-\d{4}$")