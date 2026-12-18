"""
Application Configuration using Pydantic Settings.

All settings are loaded from environment variables with validation.
"""
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings with environment variable support."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # -------------------------------------------------------------------------
    # Application
    # -------------------------------------------------------------------------
    APP_NAME: str = "MotoParts API"
    APP_ENV: str = "development"
    APP_DEBUG: bool = True
    API_PREFIX: str = "/api/v1"
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # -------------------------------------------------------------------------
    # Database
    # -------------------------------------------------------------------------
    DATABASE_URL: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/motoparts",
        description="Primary database connection string",
    )
    TEST_DATABASE_URL: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/motoparts_test",
        description="Test database connection string",
    )
    DB_POOL_SIZE: int = 20
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 3600

    # -------------------------------------------------------------------------
    # Redis
    # -------------------------------------------------------------------------
    REDIS_URL: str = "redis://localhost:6379/0"
    REDIS_PROTOCOL: int = 2
    REDIS_MAX_CONNECTIONS: int = 50
    REDIS_SOCKET_TIMEOUT: int = 5
    REDIS_SOCKET_CONNECT_TIMEOUT: int = 5

    # -------------------------------------------------------------------------
    # JWT Authentication
    # -------------------------------------------------------------------------
    JWT_SECRET_KEY: str = Field(
        default="dev-only-jwt-secret-key-change-before-production-minimum-64-chars!!",
        min_length=32,
        description="Secret key for JWT signing (HS256) or key encryption",
    )
    JWT_ALGORITHM: str = "RS256"
    JWT_PRIVATE_KEY_PATH: str = "./keys/jwt_private.pem"
    JWT_PUBLIC_KEY_PATH: str = "./keys/jwt_public.pem"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    REFRESH_TOKEN_ROTATION: bool = True
    REFRESH_TOKEN_REUSE_DETECTION: bool = True
    PII_ENCRYPTION_KEY: str = Field(
        default="dev-only-pii-aes-key-change-before-production-32bytes!",
        min_length=32,
        description="Secret key used to derive AES-256-GCM key for PII encryption",
    )

    # -------------------------------------------------------------------------
    # OTP Settings (Customer Authentication)
    # -------------------------------------------------------------------------
    OTP_SECRET_KEY: str = Field(
        default="dev-only-otp-secret-key-change-before-production-32chars!",
        min_length=32,
        description="Secret key for OTP hashing",
    )
    OTP_EXPIRE_SECONDS: int = 300
    OTP_RESEND_SECONDS: int = 60
    OTP_MAX_ATTEMPTS: int = 5
    OTP_LENGTH: int = 6
    OTP_RATE_LIMIT_PER_EMAIL: int = 5
    OTP_RATE_LIMIT_PER_IP: int = 10

    # -------------------------------------------------------------------------
    # SMTP Email
    # -------------------------------------------------------------------------
    SMTP_ENABLED: bool = False
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = "noreply@motoparts.example"
    SMTP_FROM_NAME: str = "MotoParts"
    SMTP_USE_TLS: bool = True
    SMTP_TIMEOUT: int = 30
    EMAIL_QUEUE_MAX_RETRIES: int = 5
    EMAIL_QUEUE_RETRY_DELAY: int = 60

    # -------------------------------------------------------------------------
    # Celery
    # -------------------------------------------------------------------------
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"
    CELERY_TASK_SERIALIZER: str = "json"
    CELERY_RESULT_SERIALIZER: str = "json"
    CELERY_ACCEPT_CONTENT: List[str] = ["json"]
    CELERY_TIMEZONE: str = "Asia/Kolkata"
    CELERY_ENABLE_UTC: bool = True
    CELERY_TASK_TRACK_STARTED: bool = True
    CELERY_TASK_TIME_LIMIT: int = 300
    CELERY_WORKER_PREFETCH_MULTIPLIER: int = 4
    CELERY_WORKER_MAX_TASKS_PER_CHILD: int = 1000

    # -------------------------------------------------------------------------
    # Storage
    # -------------------------------------------------------------------------
    STORAGE_BACKEND: str = "local"
    LOCAL_STORAGE_PATH: str = "./storage"
    LOCAL_STORAGE_URL: str = "/storage"
    S3_ACCESS_KEY: Optional[str] = None
    S3_SECRET_KEY: Optional[str] = None
    S3_BUCKET_NAME: str = "motoparts-media"
    S3_REGION: str = "ap-south-1"
    S3_ENDPOINT_URL: Optional[str] = None
    S3_PUBLIC_URL: Optional[str] = None

    # -------------------------------------------------------------------------
    # Frontend & CORS
    # -------------------------------------------------------------------------
    FRONTEND_URL: str = "http://localhost:3000"
    CORS_ORIGINS: List[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    ALLOWED_HOSTS: List[str] = ["localhost", "127.0.0.1", "0.0.0.0"]

    # -------------------------------------------------------------------------
    # Currency & Localization
    # -------------------------------------------------------------------------
    DEFAULT_CURRENCY: str = "INR"
    DEFAULT_TIMEZONE: str = "Asia/Kolkata"
    DEFAULT_LOCALE: str = "en_IN"
    SUPPORTED_LOCALES: List[str] = ["en_IN", "hi_IN"]

    # -------------------------------------------------------------------------
    # Business Settings
    # -------------------------------------------------------------------------
    FREE_SHIPPING_THRESHOLD: float = 1999.0
    STANDARD_SHIPPING_COST: float = 99.0
    EXPRESS_SHIPPING_COST: float = 149.0
    EXPRESS_FREE_THRESHOLD: float = 0.0
    DEFAULT_GST_RATE: float = 18.0
    ORDER_NUMBER_PREFIX: str = "ORD"
    RETURN_WINDOW_DAYS: int = 10
    IDEMPOTENCY_KEY_EXPIRE_HOURS: int = 24
    DEFAULT_MIN_STOCK_LEVEL: int = 5
    DEFAULT_REORDER_POINT: int = 10
    DEFAULT_REORDER_QUANTITY: int = 50
    RESERVATION_EXPIRY_MINUTES: int = 15

    # -------------------------------------------------------------------------
    # Security
    # -------------------------------------------------------------------------
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_AUTH_SEND_OTP: int = 5
    RATE_LIMIT_AUTH_VERIFY_OTP: int = 10
    RATE_LIMIT_AUTH_LOGIN: int = 10
    RATE_LIMIT_API_GENERAL: int = 100
    RATE_LIMIT_API_SEARCH: int = 30
    RATE_LIMIT_UPLOAD: int = 20
    TRUSTED_PROXIES: List[str] = ["127.0.0.1", "::1"]

    # -------------------------------------------------------------------------
    # Logging
    # -------------------------------------------------------------------------
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "json"
    LOG_FILE_PATH: str = "./logs/app.log"
    LOG_MAX_BYTES: int = 10485760
    LOG_BACKUP_COUNT: int = 5

    # -------------------------------------------------------------------------
    # Health Checks
    # -------------------------------------------------------------------------
    HEALTH_CHECK_DB_TIMEOUT: int = 5
    HEALTH_CHECK_REDIS_TIMEOUT: int = 3
    HEALTH_CHECK_STORAGE_TIMEOUT: int = 3

    # -------------------------------------------------------------------------
    # Feature Flags
    # -------------------------------------------------------------------------
    FEATURE_GUEST_CHECKOUT: bool = True
    FEATURE_WISHLIST: bool = True
    FEATURE_REVIEWS: bool = True
    FEATURE_COMPARE: bool = True
    FEATURE_LOYALTY_POINTS: bool = False
    FEATURE_ONLINE_PAYMENTS: bool = False

    # -------------------------------------------------------------------------
    # Validators
    # -------------------------------------------------------------------------
    @field_validator("APP_ENV")
    @classmethod
    def validate_app_env(cls, v: str) -> str:
        allowed = ["development", "staging", "production"]
        if v not in allowed:
            raise ValueError(f"APP_ENV must be one of {allowed}")
        return v

    @field_validator("LOG_FORMAT")
    @classmethod
    def validate_log_format(cls, v: str) -> str:
        allowed = ["json", "console"]
        if v not in allowed:
            raise ValueError(f"LOG_FORMAT must be one of {allowed}")
        return v

    @field_validator("STORAGE_BACKEND")
    @classmethod
    def validate_storage_backend(cls, v: str) -> str:
        allowed = ["local", "s3"]
        if v not in allowed:
            raise ValueError(f"STORAGE_BACKEND must be one of {allowed}")
        return v

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, v: str | List[str]) -> List[str]:
        if isinstance(v, str):
            return [origin.strip() for origin in v.split(",")]
        return v

    @field_validator("ALLOWED_HOSTS", mode="before")
    @classmethod
    def parse_allowed_hosts(cls, v: str | List[str]) -> List[str]:
        if isinstance(v, str):
            return [host.strip() for host in v.split(",")]
        return v

    @field_validator("TRUSTED_PROXIES", mode="before")
    @classmethod
    def parse_trusted_proxies(cls, v: str | List[str]) -> List[str]:
        if isinstance(v, str):
            return [proxy.strip() for proxy in v.split(",")]
        return v

    @field_validator("SUPPORTED_LOCALES", mode="before")
    @classmethod
    def parse_supported_locales(cls, v: str | List[str]) -> List[str]:
        if isinstance(v, str):
            return [locale.strip() for locale in v.split(",")]
        return v

    # -------------------------------------------------------------------------
    # Computed Properties
    # -------------------------------------------------------------------------
    @property
    def is_development(self) -> bool:
        return self.APP_ENV == "development"

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def jwt_private_key_path(self) -> Path:
        return Path(self.JWT_PRIVATE_KEY_PATH)

    @property
    def jwt_public_key_path(self) -> Path:
        return Path(self.JWT_PUBLIC_KEY_PATH)


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


# Export singleton
settings = get_settings()