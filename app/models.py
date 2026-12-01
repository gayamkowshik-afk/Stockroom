"""SQLAlchemy ORM models."""

import enum
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base
from .money import from_cents


class Role(enum.StrEnum):
    admin = "admin"  # everything, including user management and archiving items
    staff = "staff"  # create/edit items and record stock movements
    viewer = "viewer"  # read-only


class MovementType(enum.StrEnum):
    IN = "in"  # stock received
    OUT = "out"  # stock removed
    ADJUST = "adjust"  # stocktake: set the quantity to a counted value


def utcnow() -> datetime:
    return datetime.now(UTC)


def _string_enum(enum_cls: type[enum.StrEnum]) -> Enum:
    # Stored as a plain VARCHAR (portable, easy to migrate) holding the enum *values*.
    return Enum(
        enum_cls,
        native_enum=False,
        length=20,
        values_callable=lambda members: [m.value for m in members],
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(_string_enum(Role), default=Role.viewer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Item(Base):
    __tablename__ = "items"
    __table_args__ = (
        CheckConstraint("quantity >= 0", name="ck_items_quantity_non_negative"),
        CheckConstraint("unit_price_cents >= 0", name="ck_items_price_non_negative"),
        CheckConstraint("reorder_level >= 0", name="ck_items_reorder_non_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(60), index=True, default="General")
    unit_price_cents: Mapped[int] = mapped_column(BigInteger)
    quantity: Mapped[int] = mapped_column(default=0)
    reorder_level: Mapped[int] = mapped_column(default=5)
    # Items are archived rather than deleted so that their movement history stays intact.
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    movements: Mapped[list["StockMovement"]] = relationship(back_populates="item")

    @property
    def unit_price(self) -> Decimal:
        return from_cents(self.unit_price_cents)


class StockMovement(Base):
    """Append-only ledger: every change to an item's quantity is recorded here."""

    __tablename__ = "stock_movements"

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    type: Mapped[MovementType] = mapped_column(_string_enum(MovementType))
    quantity_change: Mapped[int]  # signed: +10 received, -3 removed
    quantity_after: Mapped[int]
    note: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )

    item: Mapped[Item] = relationship(back_populates="movements")
    user: Mapped[User] = relationship()

    @property
    def item_sku(self) -> str:
        return self.item.sku

    @property
    def item_name(self) -> str:
        return self.item.name

    @property
    def username(self) -> str:
        return self.user.username
