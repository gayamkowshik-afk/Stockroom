"""Populate the database with demo users, items and movement history.

For local development and demos only:

    python -m app.seed
    python -m app.seed --password "my-demo-password"

It is idempotent (it does nothing if items already exist) and refuses to run when
ENVIRONMENT=production unless --force is given.
"""

import argparse
import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import get_settings
from .database import Base, SessionLocal, engine
from .models import Item, MovementType, Role, User
from .money import to_cents
from .security import hash_password
from .services import apply_movement

DEMO_PASSWORD = "demo-password-123"
DEMO_USERS = (("admin", Role.admin), ("staff", Role.staff), ("viewer", Role.viewer))

# (sku, name, category, unit price, quantity now, reorder level)
DEMO_ITEMS = [
    ("EL-1001", "USB-C Cable 1m", "Electronics", "6.99", 120, 40),
    ("EL-1002", "Wireless Mouse", "Electronics", "14.50", 35, 20),
    ("EL-1003", "Mechanical Keyboard", "Electronics", "59.00", 12, 15),
    ("EL-1004", "27-inch Monitor", "Electronics", "189.99", 8, 5),
    ("EL-1005", "HDMI Adapter", "Electronics", "9.25", 0, 10),
    ("EL-1006", "Webcam 1080p", "Electronics", "39.90", 22, 10),
    ("EL-1007", "Laptop Stand", "Electronics", "24.00", 30, 10),
    ("EL-1008", "Power Strip 6-way", "Electronics", "17.80", 3, 10),
    ("OF-2001", "A4 Paper (500 sheets)", "Office", "4.50", 300, 100),
    ("OF-2002", "Ballpoint Pens (box of 50)", "Office", "8.20", 45, 20),
    ("OF-2003", "Sticky Notes 12-pack", "Office", "5.60", 6, 15),
    ("OF-2004", "Stapler", "Office", "7.30", 18, 5),
    ("OF-2005", "Whiteboard Markers (4)", "Office", "6.10", 0, 8),
    ("OF-2006", "Desk Organizer", "Office", "12.75", 27, 8),
    ("WH-3001", "Packing Tape Roll", "Warehouse", "2.15", 210, 80),
    ("WH-3002", "Cardboard Box 40x30x20", "Warehouse", "1.35", 500, 200),
    ("WH-3003", "Pallet Wrap", "Warehouse", "13.90", 9, 10),
    ("WH-3004", "Safety Gloves (pair)", "Warehouse", "3.80", 64, 30),
    ("WH-3005", "Barcode Labels (1000)", "Warehouse", "11.40", 25, 10),
    ("WH-3006", "Hand Trolley", "Warehouse", "89.00", 4, 2),
    ("KT-4001", "Coffee Beans 1kg", "Kitchen", "18.90", 14, 6),
    ("KT-4002", "Paper Cups (100)", "Kitchen", "4.95", 11, 12),
    ("KT-4003", "Hand Sanitizer 500ml", "Kitchen", "6.40", 38, 15),
    ("KT-4004", "Disinfectant Wipes", "Kitchen", "5.25", 2, 10),
]

OUT_NOTES = ["Order #1042", "Order #1043", "Order #1047", "Sent to branch office", "Internal use"]
IN_NOTES = ["Supplier delivery", "Restock", "Customer return"]


def _history(rng: random.Random, final_quantity: int):
    """Invent a believable movement history that ends at ``final_quantity``.

    Built backwards from the final quantity so that stock never goes negative at any point.
    Returns (starting quantity, events oldest-first) where each event is (days_ago, kind, amount).
    """
    quantity = final_quantity
    events = []
    for days_ago in sorted(rng.sample(range(1, 29), k=rng.randint(3, 7))):  # newest first
        kind = rng.choice(["out", "out", "in"])
        amount = rng.randint(1, max(3, final_quantity // 4))
        if kind == "in":
            amount = min(amount, quantity)
            if amount == 0:
                kind, amount = "out", rng.randint(1, 5)
        quantity = quantity - amount if kind == "in" else quantity + amount
        events.append((days_ago, kind, amount))
    return quantity, list(reversed(events))


def seed_demo(db: Session, password: str = DEMO_PASSWORD) -> bool:
    """Create demo data. Returns False (and changes nothing) if items already exist."""
    if db.scalar(select(func.count(Item.id))):
        return False

    users: dict[str, User] = {}
    for username, role in DEMO_USERS:
        user = db.scalar(select(User).where(User.username == username))
        if user is None:
            user = User(username=username, hashed_password=hash_password(password), role=role)
            db.add(user)
        users[username] = user
    db.flush()

    rng = random.Random(42)  # fixed seed: the demo data is the same on every machine
    now = datetime.now(UTC)
    staff = users["staff"]

    for sku, name, category, price, final_quantity, reorder in DEMO_ITEMS:
        item = Item(
            sku=sku,
            name=name,
            category=category,
            description="",
            unit_price_cents=to_cents(Decimal(price)),
            reorder_level=reorder,
            quantity=0,
            created_at=now - timedelta(days=30),
        )
        db.add(item)
        db.flush()

        start, events = _history(rng, final_quantity)
        if start > 0:
            apply_movement(
                db,
                item,
                MovementType.IN,
                start,
                staff.id,
                "Initial stock",
                created_at=now - timedelta(days=30),
            )
        for days_ago, kind, amount in events:
            is_in = kind == "in"
            apply_movement(
                db,
                item,
                MovementType.IN if is_in else MovementType.OUT,
                amount,
                staff.id,
                rng.choice(IN_NOTES if is_in else OUT_NOTES),
                created_at=now - timedelta(days=days_ago, hours=rng.randint(0, 8)),
            )
    db.commit()
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Load demo data into the database.")
    parser.add_argument("--password", default=DEMO_PASSWORD, help="password for the demo users")
    parser.add_argument("--force", action="store_true", help="allow running in production")
    args = parser.parse_args()

    if get_settings().is_production and not args.force:
        raise SystemExit("Refusing to load demo data with ENVIRONMENT=production (use --force).")

    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        if not seed_demo(db, args.password):
            print("Items already exist; nothing to do.")
            return
    print("Demo data loaded. Sign in with any of these accounts:")
    for username, role in DEMO_USERS:
        print(f"  {username:<7} ({role.value})  password: {args.password}")


if __name__ == "__main__":
    main()
