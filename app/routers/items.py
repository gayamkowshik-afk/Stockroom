"""Item catalogue: list/search, create, update, archive."""

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from ..deps import DB, AdminUser, StaffUser, get_current_user
from ..models import Item, MovementType
from ..money import to_cents
from ..schemas import ItemCreate, ItemOut, ItemUpdate, Page
from ..services import apply_movement

# Every route here requires a logged-in user; write routes additionally require a role.
router = APIRouter(prefix="/api/items", tags=["items"], dependencies=[Depends(get_current_user)])

SKU_TAKEN = "An item with that SKU already exists (it may be archived)"


def _escape_like(value: str) -> str:
    """Escape LIKE wildcards so that a search for '50%' matches literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _get_active_item(db: DB, item_id: int) -> Item:
    item = db.scalar(select(Item).where(Item.id == item_id, Item.is_active.is_(True)))
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item not found")
    return item


def _ensure_sku_free(db: DB, sku: str, exclude_id: int | None = None) -> None:
    stmt = select(Item.id).where(Item.sku == sku)
    if exclude_id is not None:
        stmt = stmt.where(Item.id != exclude_id)
    if db.scalar(stmt) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, SKU_TAKEN)


@router.get("", response_model=Page[ItemOut])
def list_items(
    db: DB,
    search: str | None = Query(None, description="Matches name or SKU, case-insensitive"),
    category: str | None = None,
    low_stock: bool = Query(False, description="Only items at or below their reorder level"),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
) -> Page[ItemOut]:
    stmt = select(Item).where(Item.is_active.is_(True))
    if search and search.strip():
        pattern = f"%{_escape_like(search.strip())}%"
        stmt = stmt.where(
            or_(Item.name.ilike(pattern, escape="\\"), Item.sku.ilike(pattern, escape="\\"))
        )
    if category:
        stmt = stmt.where(Item.category == category)
    if low_stock:
        stmt = stmt.where(Item.quantity <= Item.reorder_level)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Item.name, Item.id).offset(skip).limit(limit)).all()
    return Page[ItemOut](
        items=[ItemOut.model_validate(row) for row in rows], total=total, skip=skip, limit=limit
    )


# Declared before "/{item_id}" so that "categories" is not parsed as an item id.
@router.get("/categories", response_model=list[str])
def list_categories(db: DB) -> list[str]:
    stmt = select(Item.category).where(Item.is_active.is_(True)).distinct().order_by(Item.category)
    return list(db.scalars(stmt))


@router.get("/{item_id}", response_model=ItemOut)
def get_item(item_id: int, db: DB) -> Item:
    return _get_active_item(db, item_id)


@router.post("", response_model=ItemOut, status_code=status.HTTP_201_CREATED)
def create_item(payload: ItemCreate, db: DB, user: StaffUser) -> Item:
    _ensure_sku_free(db, payload.sku)
    item = Item(
        sku=payload.sku,
        name=payload.name,
        description=payload.description,
        category=payload.category,
        unit_price_cents=to_cents(payload.unit_price),
        reorder_level=payload.reorder_level,
        quantity=0,
    )
    db.add(item)
    try:
        db.flush()  # assigns item.id
        if payload.quantity > 0:
            apply_movement(
                db, item, MovementType.IN, payload.quantity, user.id, note="Initial stock"
            )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, SKU_TAKEN) from None
    db.refresh(item)
    return item


@router.patch("/{item_id}", response_model=ItemOut)
def update_item(item_id: int, payload: ItemUpdate, db: DB, user: StaffUser) -> Item:
    item = _get_active_item(db, item_id)
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    if "unit_price" in changes:
        changes["unit_price_cents"] = to_cents(changes.pop("unit_price"))
    if "sku" in changes and changes["sku"] != item.sku:
        _ensure_sku_free(db, changes["sku"], exclude_id=item.id)
    for field, value in changes.items():
        setattr(item, field, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, SKU_TAKEN) from None
    db.refresh(item)
    return item


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_item(item_id: int, db: DB, admin: AdminUser) -> Response:
    item = _get_active_item(db, item_id)
    item.is_active = False
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
