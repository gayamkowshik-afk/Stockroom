"""Aggregate reports for the dashboard, plus a CSV export of the movement ledger."""

import csv
import io

from fastapi import APIRouter, Depends, Response
from sqlalchemy import case, func, select
from sqlalchemy.orm import joinedload

from ..deps import DB, get_current_user
from ..models import Item, StockMovement
from ..money import from_cents
from ..schemas import CategoryStat, ItemOut, Summary
from ..timeutil import as_utc

router = APIRouter(
    prefix="/api/reports", tags=["reports"], dependencies=[Depends(get_current_user)]
)

EXPORT_ROW_LIMIT = 10_000


@router.get("/summary", response_model=Summary)
def summary(db: DB) -> Summary:
    row = db.execute(
        select(
            func.count(Item.id),
            func.coalesce(func.sum(Item.quantity), 0),
            func.coalesce(func.sum(Item.quantity * Item.unit_price_cents), 0),
            func.coalesce(func.sum(case((Item.quantity <= Item.reorder_level, 1), else_=0)), 0),
            func.coalesce(func.sum(case((Item.quantity == 0, 1), else_=0)), 0),
        ).where(Item.is_active.is_(True))
    ).one()
    return Summary(
        total_items=int(row[0]),
        total_units=int(row[1]),
        total_value=from_cents(int(row[2])),
        low_stock_count=int(row[3]),
        out_of_stock_count=int(row[4]),
    )


@router.get("/by-category", response_model=list[CategoryStat])
def by_category(db: DB) -> list[CategoryStat]:
    value = func.coalesce(func.sum(Item.quantity * Item.unit_price_cents), 0)
    rows = db.execute(
        select(
            Item.category,
            func.count(Item.id),
            func.coalesce(func.sum(Item.quantity), 0),
            value,
        )
        .where(Item.is_active.is_(True))
        .group_by(Item.category)
        .order_by(value.desc(), Item.category)
    ).all()
    return [
        CategoryStat(
            category=category, item_count=int(count), units=int(units), value=from_cents(int(val))
        )
        for category, count, units, val in rows
    ]


@router.get("/low-stock", response_model=list[ItemOut])
def low_stock(db: DB) -> list[Item]:
    """Items at or below their reorder level, most urgent (largest shortfall) first."""
    stmt = (
        select(Item)
        .where(Item.is_active.is_(True), Item.quantity <= Item.reorder_level)
        .order_by(Item.quantity - Item.reorder_level, Item.name)
        .limit(100)
    )
    return list(db.scalars(stmt))


def _csv_safe(value: object) -> object:
    """Neutralise spreadsheet formula injection in text cells.

    Excel and friends treat a cell starting with = + - @ as a formula, and fields such as the
    note are free text typed by users. Numbers (e.g. a change of -3) are left untouched.
    """
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


@router.get("/movements.csv")
def export_movements(db: DB) -> Response:
    rows = db.scalars(
        select(StockMovement)
        .options(joinedload(StockMovement.item), joinedload(StockMovement.user))
        .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
        .limit(EXPORT_ROW_LIMIT)
    ).all()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["timestamp_utc", "sku", "item", "type", "change", "quantity_after", "user", "note"]
    )
    for m in rows:
        writer.writerow(
            [
                _csv_safe(value)
                for value in (
                    as_utc(m.created_at).isoformat(timespec="seconds"),
                    m.item.sku,
                    m.item.name,
                    m.type.value,
                    m.quantity_change,
                    m.quantity_after,
                    m.user.username,
                    m.note,
                )
            ]
        )
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="stock-movements.csv"'},
    )
