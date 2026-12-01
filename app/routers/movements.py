"""Stock movements: record stock in/out/adjustments and browse the ledger."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from ..deps import DB, StaffUser, get_current_user
from ..models import Item, StockMovement
from ..schemas import MovementCreate, MovementOut, Page
from ..services import InsufficientStockError, apply_movement

router = APIRouter(
    prefix="/api/movements", tags=["movements"], dependencies=[Depends(get_current_user)]
)


@router.post("", response_model=MovementOut, status_code=status.HTTP_201_CREATED)
def create_movement(payload: MovementCreate, db: DB, user: StaffUser) -> StockMovement:
    # SELECT ... FOR UPDATE locks the row on PostgreSQL, so two simultaneous "remove 5" requests
    # cannot both read the same quantity and push stock below zero. (SQLite ignores the lock
    # clause; it serialises writers anyway.)
    item = db.scalar(
        select(Item).where(Item.id == payload.item_id, Item.is_active.is_(True)).with_for_update()
    )
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item not found")
    try:
        movement = apply_movement(
            db, item, payload.type, payload.quantity, user.id, note=payload.note
        )
    except InsufficientStockError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    db.commit()
    db.refresh(movement)
    return movement


@router.get("", response_model=Page[MovementOut])
def list_movements(
    db: DB,
    item_id: int | None = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
) -> Page[MovementOut]:
    stmt = select(StockMovement)
    if item_id is not None:
        stmt = stmt.where(StockMovement.item_id == item_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.options(joinedload(StockMovement.item), joinedload(StockMovement.user))
        .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
        .offset(skip)
        .limit(limit)
    ).all()
    return Page[MovementOut](
        items=[MovementOut.model_validate(row) for row in rows],
        total=total,
        skip=skip,
        limit=limit,
    )
