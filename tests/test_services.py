from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from app.config import INSECURE_DEFAULT_SECRET, Settings
from app.models import Item, MovementType, Role, StockMovement, User
from app.money import from_cents, to_cents
from app.security import hash_password, verify_password
from app.seed import seed_demo
from app.services import InsufficientStockError, apply_movement, bootstrap_admin


def _item_and_user(db, quantity=10):
    user = User(username="u", hashed_password="x", role=Role.staff)
    item = Item(sku="S", name="Thing", unit_price_cents=100, quantity=quantity)
    db.add_all([user, item])
    db.flush()
    return item, user


# ----------------------------------------------------------------------- apply_movement


def test_apply_movement_in_out_adjust(db):
    item, user = _item_and_user(db, quantity=10)
    apply_movement(db, item, MovementType.IN, 5, user.id)
    assert item.quantity == 15
    apply_movement(db, item, MovementType.OUT, 6, user.id)
    assert item.quantity == 9
    movement = apply_movement(db, item, MovementType.ADJUST, 4, user.id)
    assert (item.quantity, movement.quantity_change, movement.quantity_after) == (4, -5, 4)


def test_apply_movement_refuses_to_go_negative(db):
    item, user = _item_and_user(db, quantity=2)
    with pytest.raises(InsufficientStockError) as error:
        apply_movement(db, item, MovementType.OUT, 3, user.id)
    assert (error.value.available, error.value.requested) == (2, 3)
    assert item.quantity == 2


def test_apply_movement_can_backdate_for_seed_data(db):
    item, user = _item_and_user(db)
    when = datetime(2026, 1, 2, 3, 4, tzinfo=UTC)
    movement = apply_movement(db, item, MovementType.IN, 1, user.id, created_at=when)
    assert movement.created_at == when


def test_database_rejects_negative_quantity_even_if_the_app_forgets(db):
    from sqlalchemy.exc import IntegrityError

    db.add(Item(sku="BAD", name="Bad", unit_price_cents=1, quantity=-1))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


# ----------------------------------------------------------------------- bootstrap_admin


def test_bootstrap_admin_creates_the_first_admin(db):
    settings = Settings(_env_file=None, admin_username="Boss", admin_password="s3cret-pass-word")
    admin = bootstrap_admin(db, settings)
    assert admin is not None
    assert admin.username == "boss"
    assert admin.role is Role.admin
    assert verify_password("s3cret-pass-word", admin.hashed_password)


def test_bootstrap_admin_does_nothing_without_a_password(db):
    assert bootstrap_admin(db, Settings(_env_file=None, admin_password="")) is None
    assert db.scalar(select(func.count(User.id))) == 0


def test_bootstrap_admin_does_nothing_when_users_exist(db):
    db.add(User(username="existing", hashed_password=hash_password("x" * 10), role=Role.viewer))
    db.commit()
    assert bootstrap_admin(db, Settings(_env_file=None, admin_password="s3cret-pass-word")) is None
    assert db.scalar(select(func.count(User.id))) == 1


# ----------------------------------------------------------------------- settings


def test_production_rejects_the_default_secret():
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(_env_file=None, environment="production", secret_key=INSECURE_DEFAULT_SECRET)


def test_production_rejects_a_short_secret():
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(_env_file=None, environment="production", secret_key="too-short")


def test_production_rejects_the_placeholder_admin_password():
    with pytest.raises(ValidationError, match="ADMIN_PASSWORD"):
        Settings(
            _env_file=None,
            environment="production",
            secret_key="x" * 40,
            admin_password="change-me-please-123",
        )


def test_production_accepts_a_proper_configuration():
    settings = Settings(
        _env_file=None, environment="production", secret_key="x" * 40, admin_password="a-real-one-1"
    )
    assert settings.is_production


@pytest.mark.parametrize("scheme", ["postgres", "postgresql"])
def test_hosting_provider_database_urls_are_normalised(scheme):
    settings = Settings(_env_file=None, database_url=f"{scheme}://u:p@host:5432/db")
    assert settings.database_url == "postgresql+psycopg://u:p@host:5432/db"


def test_sqlite_urls_are_left_alone():
    assert Settings(_env_file=None, database_url="sqlite:///x.db").database_url == "sqlite:///x.db"


# ----------------------------------------------------------------------- money


@pytest.mark.parametrize(
    ("amount", "cents"),
    [("0", 0), ("0.01", 1), ("12.50", 1250), ("19.99", 1999), ("99999999.99", 9999999999)],
)
def test_money_round_trip(amount, cents):
    assert to_cents(Decimal(amount)) == cents
    assert from_cents(cents) == Decimal(amount)


# ----------------------------------------------------------------------- time


def test_as_utc_handles_naive_and_aware_datetimes():
    from datetime import timedelta, timezone

    from app.timeutil import as_utc

    naive = datetime(2026, 1, 2, 3, 4, 5)  # what SQLite returns: already UTC, zone missing
    assert as_utc(naive) == datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)

    ist = timezone(timedelta(hours=5, minutes=30))  # what PostgreSQL may return
    aware = datetime(2026, 1, 2, 8, 34, 5, tzinfo=ist)
    converted = as_utc(aware)
    assert converted == aware  # same instant ...
    assert converted.utcoffset() == timedelta(0)  # ... expressed in UTC
    assert converted.hour == 3


# ----------------------------------------------------------------------- seed data


def test_seed_demo_creates_consistent_data_and_is_idempotent(db):
    assert seed_demo(db) is True
    assert seed_demo(db) is False  # second run changes nothing

    assert db.scalar(select(func.count(User.id))) == 3
    assert db.scalar(select(func.count(Item.id))) == 24

    # The ledger must agree with the stored quantities, and stock must never dip below zero.
    for item in db.scalars(select(Item)):
        movements = db.scalars(
            select(StockMovement)
            .where(StockMovement.item_id == item.id)
            .order_by(StockMovement.created_at, StockMovement.id)
        ).all()
        running = 0
        for movement in movements:
            running += movement.quantity_change
            assert running == movement.quantity_after >= 0
        assert running == item.quantity
