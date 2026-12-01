"""Pydantic models: request validation and response shapes."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Generic, Self, TypeVar

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    computed_field,
    field_validator,
    model_validator,
)

from .models import MovementType, Role
from .timeutil import as_utc

UTCDateTime = Annotated[datetime, AfterValidator(as_utc)]

Username = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        min_length=3,
        max_length=50,
        pattern=r"^[A-Za-z0-9_.-]+$",
    ),
]
SKU = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_upper=True,
        min_length=1,
        max_length=40,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$",
    ),
]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Category = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Price = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
ReorderLevel = Annotated[int, Field(ge=0, le=1_000_000)]

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    skip: int
    limit: int


# --------------------------------------------------------------------------- auth & users


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


def _check_password_length(value: str) -> str:
    # bcrypt only looks at the first 72 bytes, so longer passwords are rejected up front.
    if len(value.encode("utf-8")) > 72:
        raise ValueError("Password must be at most 72 bytes long")
    return value


Password = Annotated[
    str, Field(min_length=8, max_length=72), AfterValidator(_check_password_length)
]


class UserCreate(BaseModel):
    username: Username
    password: Password
    role: Role = Role.viewer


class UserUpdate(BaseModel):
    role: Role | None = None
    is_active: bool | None = None
    password: Password | None = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: Role
    is_active: bool
    created_at: UTCDateTime


# --------------------------------------------------------------------------- items


class ItemCreate(BaseModel):
    sku: SKU
    name: Name
    description: str = Field(default="", max_length=2000)
    category: Category = "General"
    unit_price: Price
    reorder_level: ReorderLevel = 5
    quantity: int = Field(default=0, ge=0, le=10_000_000, description="Initial stock on hand")


class ItemUpdate(BaseModel):
    """Partial update. Quantity is intentionally absent: it only changes via stock movements."""

    sku: SKU | None = None
    name: Name | None = None
    description: str | None = Field(default=None, max_length=2000)
    category: Category | None = None
    unit_price: Price | None = None
    reorder_level: ReorderLevel | None = None


class ItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    sku: str
    name: str
    description: str
    category: str
    unit_price: Decimal
    quantity: int
    reorder_level: int
    is_active: bool
    created_at: UTCDateTime
    updated_at: UTCDateTime

    @computed_field
    @property
    def low_stock(self) -> bool:
        return self.quantity <= self.reorder_level


# --------------------------------------------------------------------------- movements


class MovementCreate(BaseModel):
    item_id: int = Field(gt=0)
    type: MovementType
    quantity: int = Field(
        ge=0,
        le=10_000_000,
        description="Units moved for 'in'/'out'. For 'adjust' this is the new counted quantity.",
    )
    note: str = Field(default="", max_length=255)

    @field_validator("note")
    @classmethod
    def _strip_note(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def _quantity_required_for_in_out(self) -> Self:
        if self.type in (MovementType.IN, MovementType.OUT) and self.quantity < 1:
            raise ValueError("quantity must be at least 1 for 'in' and 'out' movements")
        return self


class MovementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    item_id: int
    item_sku: str
    item_name: str
    username: str
    type: MovementType
    quantity_change: int
    quantity_after: int
    note: str
    created_at: UTCDateTime


# --------------------------------------------------------------------------- reports


class Summary(BaseModel):
    total_items: int
    total_units: int
    total_value: Decimal
    low_stock_count: int = Field(description="Items with quantity <= reorder level (includes 0)")
    out_of_stock_count: int


class CategoryStat(BaseModel):
    category: str
    item_count: int
    units: int
    value: Decimal
