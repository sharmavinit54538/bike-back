"""
Concurrency-safe inventory reservation, fulfillment, release, and adjustment service.
"""
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import RESERVATION_EXPIRY_MINUTES
from app.core.exceptions import InsufficientStockError, NotFoundError, ValidationError
from app.models.catalog import Product
from app.models.enums import InventoryTransactionType
from app.models.inventory import Inventory, InventoryReservation, InventoryTransaction


async def get_locked_default_inventory(
    db: AsyncSession, product_id: uuid.UUID
) -> tuple[Inventory, Product]:
    """Fetch default inventory row with SELECT FOR UPDATE, creating one synced from Product if absent."""
    prod_res = await db.execute(
        select(Product)
        .where(Product.id == product_id, Product.deleted_at.is_(None))
        .with_for_update()
    )
    product = prod_res.scalar_one_or_none()
    if product is None:
        raise NotFoundError(message="Product not found", resource_type="product")

    inv_res = await db.execute(
        select(Inventory)
        .where(Inventory.product_id == product_id, Inventory.warehouse_id.is_(None))
        .with_for_update()
    )
    inv = inv_res.scalar_one_or_none()
    if inv is None:
        inv = Inventory(
            product_id=product.id,
            warehouse_id=None,
            available_quantity=max(0, product.stock_quantity),
            reserved_quantity=0,
            damaged_quantity=0,
            returned_quantity=0,
            reorder_point=max(product.min_stock_level * 2, 10),
        )
        db.add(inv)
        await db.flush()
    return inv, product


async def reserve_stock_for_reference(
    db: AsyncSession,
    *,
    items: list[tuple[uuid.UUID, int]],
    reference_type: str,
    reference_id: uuid.UUID,
    ttl_minutes: int = RESERVATION_EXPIRY_MINUTES,
    performed_by: Optional[uuid.UUID] = None,
) -> list[InventoryReservation]:
    """Atomically reserve stock for a cart/checkout or order with row-level locks."""
    # Release any prior unfulfilled reservations for this reference first
    await release_reservations_for_reference(
        db,
        reference_type=reference_type,
        reference_id=reference_id,
        reason="replaced",
        performed_by=performed_by,
    )

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=ttl_minutes)
    created: list[InventoryReservation] = []

    # Sort by product_id to prevent lock ordering deadlocks
    for product_id, quantity in sorted(items, key=lambda x: str(x[0])):
        if quantity <= 0:
            raise ValidationError(message="Quantity must be positive")
        inv, product = await get_locked_default_inventory(db, product_id)
        if inv.available_quantity < quantity:
            raise InsufficientStockError(
                message=f"Insufficient stock for {product.name}",
                product_id=str(product.id),
                requested=quantity,
                available=inv.available_quantity,
            )

        qty_before = inv.available_quantity
        inv.available_quantity -= quantity
        inv.reserved_quantity += quantity
        inv.version += 1
        product.stock_quantity = inv.available_quantity

        res_row = InventoryReservation(
            product_id=product.id,
            warehouse_id=inv.warehouse_id,
            quantity=quantity,
            reference_type=reference_type,
            reference_id=reference_id,
            expires_at=expires_at,
        )
        db.add(res_row)
        db.add(
            InventoryTransaction(
                product_id=product.id,
                warehouse_id=inv.warehouse_id,
                type=InventoryTransactionType.RESERVATION,
                quantity_change=-quantity,
                quantity_before=qty_before,
                quantity_after=inv.available_quantity,
                reference_type=reference_type,
                reference_id=reference_id,
                notes=f"Reserved {quantity} units for {reference_type}",
                performed_by=performed_by,
            )
        )
        created.append(res_row)

    await db.flush()
    return created


async def fulfill_reservations_for_reference(
    db: AsyncSession,
    *,
    reference_type: str,
    reference_id: uuid.UUID,
    performed_by: Optional[uuid.UUID] = None,
) -> int:
    """Mark active reservations as fulfilled and deduct reserved_quantity."""
    res = await db.execute(
        select(InventoryReservation)
        .where(
            InventoryReservation.reference_type == reference_type,
            InventoryReservation.reference_id == reference_id,
            InventoryReservation.fulfilled_at.is_(None),
            InventoryReservation.released_at.is_(None),
        )
        .order_by(InventoryReservation.product_id)
        .with_for_update()
    )
    rows = list(res.scalars().all())
    now = datetime.now(timezone.utc)

    for row in rows:
        inv, _ = await get_locked_default_inventory(db, row.product_id)
        inv.reserved_quantity = max(0, inv.reserved_quantity - row.quantity)
        inv.version += 1
        row.fulfilled_at = now
        db.add(
            InventoryTransaction(
                product_id=row.product_id,
                warehouse_id=inv.warehouse_id,
                type=InventoryTransactionType.RESERVATION_FULFILL,
                quantity_change=0,
                quantity_before=inv.available_quantity,
                quantity_after=inv.available_quantity,
                reference_type=reference_type,
                reference_id=reference_id,
                notes=f"Fulfilled reservation of {row.quantity} units",
                performed_by=performed_by,
            )
        )

    await db.flush()
    return len(rows)


async def release_reservations_for_reference(
    db: AsyncSession,
    *,
    reference_type: str,
    reference_id: uuid.UUID,
    reason: str = "cancelled",
    performed_by: Optional[uuid.UUID] = None,
) -> int:
    """Release unfulfilled reservations back into available stock."""
    res = await db.execute(
        select(InventoryReservation)
        .where(
            InventoryReservation.reference_type == reference_type,
            InventoryReservation.reference_id == reference_id,
            InventoryReservation.fulfilled_at.is_(None),
            InventoryReservation.released_at.is_(None),
        )
        .order_by(InventoryReservation.product_id)
        .with_for_update()
    )
    rows = list(res.scalars().all())
    now = datetime.now(timezone.utc)

    for row in rows:
        inv, product = await get_locked_default_inventory(db, row.product_id)
        qty_before = inv.available_quantity
        inv.available_quantity += row.quantity
        inv.reserved_quantity = max(0, inv.reserved_quantity - row.quantity)
        inv.version += 1
        product.stock_quantity = inv.available_quantity

        row.released_at = now
        row.release_reason = reason
        db.add(
            InventoryTransaction(
                product_id=row.product_id,
                warehouse_id=inv.warehouse_id,
                type=InventoryTransactionType.RESERVATION_RELEASE,
                quantity_change=row.quantity,
                quantity_before=qty_before,
                quantity_after=inv.available_quantity,
                reference_type=reference_type,
                reference_id=reference_id,
                notes=f"Released reservation ({reason}): +{row.quantity}",
                performed_by=performed_by,
            )
        )

    await db.flush()
    return len(rows)


async def restore_stock_on_return(
    db: AsyncSession,
    *,
    product_id: uuid.UUID,
    quantity: int,
    return_id: uuid.UUID,
    performed_by: Optional[uuid.UUID] = None,
) -> None:
    """Restore inventory when a returned item passes inspection."""
    inv, product = await get_locked_default_inventory(db, product_id)
    qty_before = inv.available_quantity
    inv.available_quantity += quantity
    inv.returned_quantity = max(0, inv.returned_quantity - quantity)
    inv.version += 1
    product.stock_quantity = inv.available_quantity

    db.add(
        InventoryTransaction(
            product_id=product_id,
            warehouse_id=inv.warehouse_id,
            type=InventoryTransactionType.RETURN,
            quantity_change=quantity,
            quantity_before=qty_before,
            quantity_after=inv.available_quantity,
            reference_type="return",
            reference_id=return_id,
            notes=f"Restocked {quantity} units from return",
            performed_by=performed_by,
        )
    )
    await db.flush()


async def adjust_inventory_admin(
    db: AsyncSession,
    *,
    product_id: uuid.UUID,
    quantity_change: int,
    tx_type: InventoryTransactionType = InventoryTransactionType.ADJUSTMENT,
    notes: Optional[str] = None,
    performed_by: Optional[uuid.UUID] = None,
) -> Inventory:
    """Admin manual stock adjustment with non-negative enforcement and audit trail."""
    inv, product = await get_locked_default_inventory(db, product_id)
    qty_before = inv.available_quantity
    new_qty = qty_before + quantity_change
    if new_qty < 0:
        raise ValidationError(
            message=f"Stock cannot be negative (current={qty_before}, delta={quantity_change})"
        )

    inv.available_quantity = new_qty
    inv.version += 1
    if quantity_change > 0:
        inv.last_restocked_at = datetime.now(timezone.utc)
    if tx_type == InventoryTransactionType.DAMAGE and quantity_change < 0:
        inv.damaged_quantity += abs(quantity_change)
    product.stock_quantity = new_qty

    db.add(
        InventoryTransaction(
            product_id=product.id,
            warehouse_id=inv.warehouse_id,
            type=tx_type,
            quantity_change=quantity_change,
            quantity_before=qty_before,
            quantity_after=new_qty,
            reference_type="adjustment",
            notes=notes or "Admin inventory adjustment",
            performed_by=performed_by,
        )
    )
    await db.flush()
    return inv
