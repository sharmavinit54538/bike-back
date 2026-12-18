"""
Custom exceptions for the application.
"""
from typing import Any, Dict, List, Optional


class AppException(Exception):
    """Base application exception."""

    def __init__(
        self,
        message: str,
        error_code: str = "INTERNAL_ERROR",
        status_code: int = 500,
        details: Optional[Dict[str, Any]] = None,
    ):
        self.message = message
        self.error_code = error_code
        self.status_code = status_code
        self.details = details or {}
        super().__init__(message)


class ValidationError(AppException):
    """Validation error with field details."""

    def __init__(
        self,
        message: str = "Validation failed",
        errors: Optional[List[Dict[str, Any]]] = None,
    ):
        super().__init__(
            message=message,
            error_code="VALIDATION_ERROR",
            status_code=400,
            details={"errors": errors or []},
        )


class AuthenticationError(AppException):
    """Authentication failed."""

    def __init__(
        self,
        message: str = "Authentication failed",
        error_code: str = "UNAUTHORIZED",
    ):
        super().__init__(
            message=message,
            error_code=error_code,
            status_code=401,
        )


class AuthorizationError(AppException):
    """Authorization failed (insufficient permissions)."""

    def __init__(
        self,
        message: str = "Insufficient permissions",
        error_code: str = "FORBIDDEN",
    ):
        super().__init__(
            message=message,
            error_code=error_code,
            status_code=403,
        )


class NotFoundError(AppException):
    """Resource not found."""

    def __init__(
        self,
        message: str = "Resource not found",
        error_code: str = "NOT_FOUND",
        resource_type: Optional[str] = None,
        resource_id: Optional[str] = None,
    ):
        details = {}
        if resource_type:
            details["resource_type"] = resource_type
        if resource_id:
            details["resource_id"] = resource_id
        super().__init__(
            message=message,
            error_code=error_code,
            status_code=404,
            details=details,
        )


class ConflictError(AppException):
    """Resource conflict (duplicate, etc.)."""

    def __init__(
        self,
        message: str = "Resource conflict",
        error_code: str = "CONFLICT",
    ):
        super().__init__(
            message=message,
            error_code=error_code,
            status_code=409,
        )


class UnprocessableEntityError(AppException):
    """Business rule violation."""

    def __init__(
        self,
        message: str = "Unprocessable entity",
        error_code: str = "UNPROCESSABLE_ENTITY",
    ):
        super().__init__(
            message=message,
            error_code=error_code,
            status_code=422,
        )


class RateLimitError(AppException):
    """Rate limit exceeded."""

    def __init__(
        self,
        message: str = "Too many requests",
        error_code: str = "RATE_LIMITED",
        retry_after: Optional[int] = None,
    ):
        details = {}
        if retry_after:
            details["retry_after_seconds"] = retry_after
        super().__init__(
            message=message,
            error_code=error_code,
            status_code=429,
            details=details,
        )


class ServiceUnavailableError(AppException):
    """Service temporarily unavailable."""

    def __init__(
        self,
        message: str = "Service temporarily unavailable",
        error_code: str = "SERVICE_UNAVAILABLE",
    ):
        super().__init__(
            message=message,
            error_code=error_code,
            status_code=503,
        )


# -------------------------------------------------------------------------
# Specific Business Exceptions
# -------------------------------------------------------------------------

class OTPExpiredError(AuthenticationError):
    """OTP has expired."""

    def __init__(self, message: str = "OTP has expired"):
        super().__init__(
            message=message,
            error_code="OTP_EXPIRED",
        )
        self.status_code = 400


class OTPInvalidError(AuthenticationError):
    """OTP is incorrect."""

    def __init__(self, message: str = "Invalid OTP", attempts_remaining: int = 0):
        super().__init__(message=message, error_code="OTP_INVALID")
        self.status_code = 400
        self.details["attempts_remaining"] = attempts_remaining


class OTPMaxAttemptsError(AuthenticationError):
    """Maximum OTP verification attempts exceeded."""

    def __init__(self, message: str = "Maximum verification attempts exceeded"):
        super().__init__(message=message, error_code="OTP_MAX_ATTEMPTS")
        self.status_code = 400


class OTPResendCooldownError(AuthenticationError):
    """OTP resend cooldown active."""

    def __init__(self, message: str = "Please wait before requesting another OTP", retry_after: int = 60):
        super().__init__(message=message, error_code="OTP_RESEND_COOLDOWN")
        self.status_code = 429
        self.details["retry_after_seconds"] = retry_after


class InsufficientStockError(UnprocessableEntityError):
    """Not enough inventory for the requested quantity."""

    def __init__(
        self,
        message: str = "Insufficient stock",
        product_id: Optional[str] = None,
        requested: int = 0,
        available: int = 0,
    ):
        super().__init__(message=message, error_code="INSUFFICIENT_STOCK")
        self.status_code = 409
        self.details.update({
            "product_id": product_id,
            "requested_quantity": requested,
            "available_quantity": available,
        })


class InvalidStatusTransitionError(UnprocessableEntityError):
    """Order status transition not allowed."""

    def __init__(
        self,
        message: str = "Invalid status transition",
        current_status: Optional[str] = None,
        requested_status: Optional[str] = None,
    ):
        super().__init__(message=message, error_code="INVALID_STATUS_TRANSITION")
        self.details.update({
            "current_status": current_status,
            "requested_status": requested_status,
        })


class CouponInvalidError(UnprocessableEntityError):
    """Coupon code invalid or expired."""

    def __init__(self, message: str = "Invalid or expired coupon"):
        super().__init__(message=message, error_code="COUPON_INVALID")
        self.status_code = 400


class CouponLimitExceededError(UnprocessableEntityError):
    """Coupon usage limit reached."""

    def __init__(self, message: str = "Coupon usage limit exceeded"):
        super().__init__(message=message, error_code="COUPON_LIMIT_EXCEEDED")
        self.status_code = 400


class AddressNotServiceableError(UnprocessableEntityError):
    """Delivery not available to address."""

    def __init__(self, message: str = "Delivery not available to this address"):
        super().__init__(message=message, error_code="ADDRESS_NOT_SERVICEABLE")
        self.status_code = 400


class OrderNotCancellableError(UnprocessableEntityError):
    """Order cannot be cancelled at current stage."""

    def __init__(self, message: str = "Order cannot be cancelled", status: Optional[str] = None):
        super().__init__(message=message, error_code="ORDER_NOT_CANCELLABLE")
        if status:
            self.details["current_status"] = status


class ReturnNotEligibleError(UnprocessableEntityError):
    """Item not eligible for return."""

    def __init__(self, message: str = "Item not eligible for return"):
        super().__init__(message=message, error_code="RETURN_NOT_ELIGIBLE")


class RefundAlreadyProcessedError(ConflictError):
    """Refund already issued for this return."""

    def __init__(self, message: str = "Refund already processed"):
        super().__init__(message=message, error_code="REFUND_ALREADY_PROCESSED")


class DeliveryOTPInvalidError(AuthenticationError):
    """Delivery OTP incorrect."""

    def __init__(self, message: str = "Invalid delivery OTP"):
        super().__init__(message=message, error_code="DELIVERY_OTP_INVALID")
        self.status_code = 400


class DeliveryOTPExpiredError(AuthenticationError):
    """Delivery OTP expired."""

    def __init__(self, message: str = "Delivery OTP has expired"):
        super().__init__(message=message, error_code="DELIVERY_OTP_EXPIRED")
        self.status_code = 400


class IdempotencyKeyError(ConflictError):
    """Idempotency key already used with different request."""

    def __init__(self, message: str = "Idempotency key conflict"):
        super().__init__(message=message, error_code="IDEMPOTENCY_KEY_CONFLICT")


# -------------------------------------------------------------------------
# Exception Handlers (for FastAPI)
# -------------------------------------------------------------------------
from fastapi import Request
from fastapi.responses import JSONResponse


def create_error_response(
    request: Request,
    exc: AppException,
    request_id: str,
) -> JSONResponse:
    """Create standardized error response."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "message": exc.message,
            "error_code": exc.error_code,
            "errors": exc.details.get("errors", []),
            "details": {k: v for k, v in exc.details.items() if k != "errors"},
            "request_id": request_id,
        },
    )


async def app_exception_handler(request: Request, exc: AppException) -> JSONResponse:
    """Handle custom application exceptions."""
    request_id = getattr(request.state, "request_id", "unknown")
    return create_error_response(request, exc, request_id)


async def validation_exception_handler(request: Request, exc: ValidationError) -> JSONResponse:
    """Handle validation exceptions."""
    request_id = getattr(request.state, "request_id", "unknown")
    return create_error_response(request, exc, request_id)