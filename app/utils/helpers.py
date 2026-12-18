"""
Shared helper utilities: UUID parsing, slugification, request metadata, and formatting.
"""
import re
import uuid
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from fastapi import Request
from slugify import slugify as _slugify

from app.core.config import settings


def try_parse_uuid(value: str) -> Optional[uuid.UUID]:
    """Parse string into UUID if valid; otherwise return None."""
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


def make_slug(text: str, max_length: int = 100) -> str:
    """Create a URL-safe slug from text."""
    slug = _slugify(text, max_length=max_length)
    return slug or f"item-{uuid.uuid4().hex[:8]}"


def round_money(amount: Decimal | float | int) -> Decimal:
    """Round monetary amount cleanly to 2 decimal places."""
    return Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def normalize_email(email: str) -> str:
    """Normalize email for consistent case-insensitive lookups."""
    return email.strip().lower()


def normalize_indian_phone(phone: str) -> str:
    """Normalize 10-digit or +91 Indian phone numbers into consistent format."""
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 10:
        return f"+91 {digits[:5]} {digits[5:]}"
    if len(digits) == 12 and digits.startswith("91"):
        local = digits[2:]
        return f"+91 {local[:5]} {local[5:]}"
    return phone.strip()


def get_client_ip(request: Request) -> str:
    """Extract client IP address respecting configured trusted proxies."""
    client_host = request.client.host if request.client else "127.0.0.1"
    if client_host in settings.TRUSTED_PROXIES:
        xff = request.headers.get("X-Forwarded-For")
        if xff:
            return xff.split(",")[0].strip()
    return client_host
