"""Business logic that is independent of HTTP."""

import logging
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import Settings
from .models import Item, MovementType, Role, StockMovement, User
from .security import hash_password

logger = logging.getLogger(__name__)


class InsufficientStockError(Exception):
    def __init__(self, available: int, requested: int) -> None:
        super().__init__(f"Only {available} in stock, cannot remove {requested}")
        self.available = available
        self.requested = requested


def apply_movement(
    db: Session,
    item: Item,
    movement_type: MovementType,
    quantity: int,
    user_id: int,
    note: str = "",
    created_at: datetime | None = None,
) -> StockMovement:
    """Change an item's quantity and record the change in the movement ledger.

    The caller owns the transaction (commit/rollback). For concurrent safety the caller should
    have loaded ``item`` with SELECT ... FOR UPDATE (see the movements router).
    """
    if movement_type is MovementType.IN:
        new_quantity = item.quantity + quantity
    elif movement_type is MovementType.OUT:
        if quantity > item.quantity:
            raise InsufficientStockError(available=item.quantity, requested=quantity)
        new_quantity = item.quantity - quantity
    else:  # ADJUST: ``quantity`` is the counted total
        new_quantity = quantity

    movement = StockMovement(
        item_id=item.id,
        user_id=user_id,
        type=movement_type,
        quantity_change=new_quantity - item.quantity,
        quantity_after=new_quantity,
        note=note.strip(),
    )
    if created_at is not None:
        movement.created_at = created_at
    item.quantity = new_quantity
    db.add(movement)
    return movement


def bootstrap_admin(db: Session, settings: Settings) -> User | None:
    """Create the first admin on an empty database, if ADMIN_PASSWORD is configured."""
    if not settings.admin_password:
        return None
    if db.scalar(select(func.count(User.id))):
        return None
    admin = User(
        username=settings.admin_username.strip().lower(),
        hashed_password=hash_password(settings.admin_password),
        role=Role.admin,
    )
    db.add(admin)
    db.commit()
    logger.info("Created initial admin user %r", admin.username)
    return admin
