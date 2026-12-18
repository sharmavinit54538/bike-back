"""
Role-based access control (RBAC) system.

Exactly three roles: CUSTOMER, ADMIN, DELIVERY
"""
from enum import Enum
from functools import wraps
from typing import Any, Callable, List, Optional, Set

from fastapi import Depends, HTTPException, status

from app.core.config import settings
from app.core.exceptions import AuthorizationError
from app.core.security import decode_access_token
from app.dependencies.auth import get_current_user
from app.models.user import User


class Role(str, Enum):
    """User roles - exactly three as per requirements."""
    CUSTOMER = "customer"
    ADMIN = "admin"
    DELIVERY = "delivery"


class Permission(str, Enum):
    """Granular permissions for fine-grained access control."""

    # Customer permissions
    CUSTOMER_PROFILE_READ = "customer:profile:read"
    CUSTOMER_PROFILE_WRITE = "customer:profile:write"
    CUSTOMER_ADDRESSES_READ = "customer:addresses:read"
    CUSTOMER_ADDRESSES_WRITE = "customer:addresses:write"
    CUSTOMER_CART_READ = "customer:cart:read"
    CUSTOMER_CART_WRITE = "customer:cart:write"
    CUSTOMER_WISHLIST_READ = "customer:wishlist:read"
    CUSTOMER_WISHLIST_WRITE = "customer:wishlist:write"
    CUSTOMER_GARAGE_READ = "customer:garage:read"
    CUSTOMER_GARAGE_WRITE = "customer:garage:write"
    CUSTOMER_ORDERS_READ = "customer:orders:read"
    CUSTOMER_ORDERS_WRITE = "customer:orders:write"
    CUSTOMER_REVIEWS_WRITE = "customer:reviews:write"

    # Admin permissions
    ADMIN_DASHBOARD_READ = "admin:dashboard:read"
    ADMIN_REPORTS_READ = "admin:reports:read"
    ADMIN_AUDIT_LOGS_READ = "admin:audit:read"
    ADMIN_SETTINGS_READ = "admin:settings:read"
    ADMIN_SETTINGS_WRITE = "admin:settings:write"
    ADMIN_USERS_READ = "admin:users:read"
    ADMIN_USERS_WRITE = "admin:users:write"
    ADMIN_PRODUCTS_READ = "admin:products:read"
    ADMIN_PRODUCTS_WRITE = "admin:products:write"
    ADMIN_CATEGORIES_READ = "admin:categories:read"
    ADMIN_CATEGORIES_WRITE = "admin:categories:write"
    ADMIN_BRANDS_READ = "admin:brands:read"
    ADMIN_BRANDS_WRITE = "admin:brands:write"
    ADMIN_BIKES_READ = "admin:bikes:read"
    ADMIN_BIKES_WRITE = "admin:bikes:write"
    ADMIN_COMPATIBILITY_READ = "admin:compatibility:read"
    ADMIN_COMPATIBILITY_WRITE = "admin:compatibility:write"
    ADMIN_INVENTORY_READ = "admin:inventory:read"
    ADMIN_INVENTORY_WRITE = "admin:inventory:write"
    ADMIN_ORDERS_READ = "admin:orders:read"
    ADMIN_ORDERS_WRITE = "admin:orders:write"
    ADMIN_DELIVERY_READ = "admin:delivery:read"
    ADMIN_DELIVERY_WRITE = "admin:delivery:write"
    ADMIN_RETURNS_READ = "admin:returns:read"
    ADMIN_RETURNS_WRITE = "admin:returns:write"
    ADMIN_COUPONS_READ = "admin:coupons:read"
    ADMIN_COUPONS_WRITE = "admin:coupons:write"
    ADMIN_BANNERS_READ = "admin:banners:read"
    ADMIN_BANNERS_WRITE = "admin:banners:write"
    ADMIN_REVIEWS_READ = "admin:reviews:read"
    ADMIN_REVIEWS_WRITE = "admin:reviews:write"
    ADMIN_SHIPPING_READ = "admin:shipping:read"
    ADMIN_SHIPPING_WRITE = "admin:shipping:write"

    # Delivery permissions
    DELIVERY_ASSIGNED_ORDERS_READ = "delivery:assigned_orders:read"
    DELIVERY_ORDER_DETAIL_READ = "delivery:order_detail:read"
    DELIVERY_PICKUP_CONFIRM = "delivery:pickup:confirm"
    DELIVERY_OUT_FOR_DELIVERY = "delivery:out_for_delivery:confirm"
    DELIVERY_COMPLETE = "delivery:complete:confirm"
    DELIVERY_FAILED = "delivery:failed:report"
    DELIVERY_PROOF_UPLOAD = "delivery:proof:upload"
    DELIVERY_COD_COLLECT = "delivery:cod:collect"
    DELIVERY_HISTORY_READ = "delivery:history:read"
    DELIVERY_SETTLEMENTS_READ = "delivery:settlements:read"


# Role to permissions mapping
ROLE_PERMISSIONS: dict[Role, Set[Permission]] = {
    Role.CUSTOMER: {
        Permission.CUSTOMER_PROFILE_READ,
        Permission.CUSTOMER_PROFILE_WRITE,
        Permission.CUSTOMER_ADDRESSES_READ,
        Permission.CUSTOMER_ADDRESSES_WRITE,
        Permission.CUSTOMER_CART_READ,
        Permission.CUSTOMER_CART_WRITE,
        Permission.CUSTOMER_WISHLIST_READ,
        Permission.CUSTOMER_WISHLIST_WRITE,
        Permission.CUSTOMER_GARAGE_READ,
        Permission.CUSTOMER_GARAGE_WRITE,
        Permission.CUSTOMER_ORDERS_READ,
        Permission.CUSTOMER_ORDERS_WRITE,
        Permission.CUSTOMER_REVIEWS_WRITE,
    },
    Role.ADMIN: {
        # All permissions
        *Permission.__members__.values(),
    },
    Role.DELIVERY: {
        Permission.DELIVERY_ASSIGNED_ORDERS_READ,
        Permission.DELIVERY_ORDER_DETAIL_READ,
        Permission.DELIVERY_PICKUP_CONFIRM,
        Permission.DELIVERY_OUT_FOR_DELIVERY,
        Permission.DELIVERY_COMPLETE,
        Permission.DELIVERY_FAILED,
        Permission.DELIVERY_PROOF_UPLOAD,
        Permission.DELIVERY_COD_COLLECT,
        Permission.DELIVERY_HISTORY_READ,
        Permission.DELIVERY_SETTLEMENTS_READ,
    },
}


def get_permissions_for_role(role: Role) -> Set[Permission]:
    """Get all permissions for a role."""
    return ROLE_PERMISSIONS.get(role, set())


def has_permission(role: Role, permission: Permission) -> bool:
    """Check if a role has a specific permission."""
    return permission in get_permissions_for_role(role)


def has_any_permission(role: Role, permissions: List[Permission]) -> bool:
    """Check if a role has any of the given permissions."""
    role_perms = get_permissions_for_role(role)
    return any(p in role_perms for p in permissions)


def has_all_permissions(role: Role, permissions: List[Permission]) -> bool:
    """Check if a role has all of the given permissions."""
    role_perms = get_permissions_for_role(role)
    return all(p in role_perms for p in permissions)


# -----------------------------------------------------------------------------
# Dependency Functions for FastAPI
# -----------------------------------------------------------------------------

def require_role(*allowed_roles: Role):
    """Dependency that requires user to have one of the allowed roles."""
    async def role_checker(current_user: User = Depends(get_current_user)) -> User:
        user_role = Role(current_user.role)
        if user_role not in allowed_roles:
            raise AuthorizationError(
                message=f"Required role: {', '.join(r.value for r in allowed_roles)}",
                error_code="FORBIDDEN",
            )
        return current_user
    return role_checker


def require_permission(*required_permissions: Permission):
    """Dependency that requires user to have all specified permissions."""
    async def permission_checker(current_user: User = Depends(get_current_user)) -> User:
        user_role = Role(current_user.role)
        if not has_all_permissions(user_role, list(required_permissions)):
            raise AuthorizationError(
                message=f"Required permissions: {', '.join(p.value for p in required_permissions)}",
                error_code="FORBIDDEN",
            )
        return current_user
    return permission_checker


def require_any_permission(*required_permissions: Permission):
    """Dependency that requires user to have at least one of the specified permissions."""
    async def permission_checker(current_user: User = Depends(get_current_user)) -> User:
        user_role = Role(current_user.role)
        if not has_any_permission(user_role, list(required_permissions)):
            raise AuthorizationError(
                message=f"Required one of: {', '.join(p.value for p in required_permissions)}",
                error_code="FORBIDDEN",
            )
        return current_user
    return permission_checker


# Common role dependencies
require_customer = require_role(Role.CUSTOMER)
require_admin = require_role(Role.ADMIN)
require_delivery = require_role(Role.DELIVERY)
require_staff = require_role(Role.ADMIN, Role.DELIVERY)  # Admin or Delivery
require_any_user = require_role(Role.CUSTOMER, Role.ADMIN, Role.DELIVERY)  # Any authenticated


# -----------------------------------------------------------------------------
# Resource Ownership Validation
# -----------------------------------------------------------------------------

async def validate_resource_ownership(
    resource_user_id: Any,
    current_user: User,
    allow_admin: bool = True,
) -> None:
    """
    Validate that the current user owns the resource or is admin.

    Args:
        resource_user_id: The user_id that owns the resource
        current_user: The current authenticated user
        allow_admin: Whether admins can bypass ownership check

    Raises:
        AuthorizationError: If user doesn't own resource and isn't admin (or admin not allowed)
    """
    if str(current_user.id) == str(resource_user_id):
        return

    if allow_admin and Role(current_user.role) == Role.ADMIN:
        return

    raise AuthorizationError(
        message="You don't have permission to access this resource",
        error_code="FORBIDDEN",
    )


async def validate_delivery_assignment(
    assignment_delivery_user_id: Any,
    current_user: User,
) -> None:
    """
    Validate that the current delivery user owns the assignment.

    Args:
        assignment_delivery_user_id: The delivery user_id assigned to the order
        current_user: The current authenticated user

    Raises:
        AuthorizationError: If user doesn't own the assignment
    """
    if Role(current_user.role) != Role.DELIVERY:
        raise AuthorizationError(
            message="Only delivery personnel can access this resource",
            error_code="FORBIDDEN",
        )

    if str(current_user.id) != str(assignment_delivery_user_id):
        raise AuthorizationError(
            message="You are not assigned to this delivery",
            error_code="FORBIDDEN",
        )