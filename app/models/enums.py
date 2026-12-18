"""
Database and domain enum definitions matching PostgreSQL enum types.
"""
from enum import Enum


class UserRole(str, Enum):
    CUSTOMER = "customer"
    ADMIN = "admin"
    DELIVERY = "delivery"


class UserStatus(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    BLOCKED = "blocked"
    PENDING_VERIFICATION = "pending_verification"


class OrderStatus(str, Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    PROCESSING = "processing"
    PACKED = "packed"
    READY_FOR_PICKUP = "ready_for_pickup"
    ASSIGNED = "assigned"
    PICKED_UP = "picked_up"
    OUT_FOR_DELIVERY = "out_for_delivery"
    DELIVERED = "delivered"
    DELIVERY_FAILED = "delivery_failed"
    RESCHEDULED = "rescheduled"
    CANCELLED = "cancelled"
    RETURN_REQUESTED = "return_requested"
    RETURN_APPROVED = "return_approved"
    RETURN_REJECTED = "return_rejected"
    RETURN_PICKED_UP = "return_picked_up"
    RETURNED = "returned"


class PaymentMethod(str, Enum):
    UPI = "upi"
    CARD = "card"
    NETBANKING = "netbanking"
    COD = "cod"


class PaymentStatus(str, Enum):
    PENDING = "pending"
    PAID = "paid"
    FAILED = "failed"
    CANCELLED = "cancelled"
    PARTIALLY_REFUNDED = "partially_refunded"
    REFUNDED = "refunded"


class AddressType(str, Enum):
    HOME = "home"
    WORK = "work"
    OTHER = "other"


class CompatibilityStatus(str, Enum):
    CONFIRMED = "confirmed"
    UNVERIFIED = "unverified"
    INCOMPATIBLE = "incompatible"


class ProductClassification(str, Enum):
    GENUINE_OEM = "genuine_oem"
    AFTERMARKET = "aftermarket"


class InventoryTransactionType(str, Enum):
    PURCHASE = "purchase"
    SALE = "sale"
    RETURN = "return"
    ADJUSTMENT = "adjustment"
    DAMAGE = "damage"
    TRANSFER = "transfer"
    RESERVATION = "reservation"
    RESERVATION_RELEASE = "reservation_release"
    RESERVATION_FULFILL = "reservation_fulfill"


class DeliveryFailureReason(str, Enum):
    CUSTOMER_UNAVAILABLE = "customer_unavailable"
    INCORRECT_ADDRESS = "incorrect_address"
    CUSTOMER_REFUSED = "customer_refused"
    PAYMENT_FAILED = "payment_failed"
    ACCESS_DENIED = "access_denied"
    VEHICLE_BREAKDOWN = "vehicle_breakdown"
    WEATHER = "weather"
    OTHER = "other"


class ReturnReason(str, Enum):
    DEFECTIVE = "defective"
    WRONG_ITEM = "wrong_item"
    NOT_AS_DESCRIBED = "not_as_described"
    CHANGED_MIND = "changed_mind"
    SIZE_FIT_ISSUE = "size_fit_issue"
    DAMAGED_IN_TRANSIT = "damaged_in_transit"
    MISSING_PARTS = "missing_parts"
    OTHER = "other"


class ReturnStatus(str, Enum):
    REQUESTED = "requested"
    APPROVED = "approved"
    REJECTED = "rejected"
    PICKUP_SCHEDULED = "pickup_scheduled"
    PICKED_UP = "picked_up"
    INSPECTION_PENDING = "inspection_pending"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class RefundStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class NotificationType(str, Enum):
    ORDER = "order"
    PROMOTION = "promotion"
    SYSTEM = "system"
    REVIEW = "review"
    DELIVERY = "delivery"
    PAYMENT = "payment"
    RETURN = "return"


class OTPPurpose(str, Enum):
    CUSTOMER_LOGIN = "customer_login"
    CUSTOMER_REGISTER = "customer_register"
    DELIVERY_VERIFICATION = "delivery_verification"
    PASSWORD_RESET = "password_reset"
    EMAIL_VERIFICATION = "email_verification"


class CouponType(str, Enum):
    PERCENTAGE = "percentage"
    FIXED = "fixed"


class BannerPosition(str, Enum):
    HOME_HERO = "home_hero"
    CATEGORY_TOP = "category_top"
    PRODUCT_PAGE = "product_page"
    CART_DRAWER = "cart_drawer"
    CHECKOUT = "checkout"
