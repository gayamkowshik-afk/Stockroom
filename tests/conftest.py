import os

# Isolate the tests from any local .env file. These must be set before the app is imported.
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["BCRYPT_ROUNDS"] = "4"  # fast hashing; production uses the default work factor
os.environ["ENVIRONMENT"] = "development"
os.environ.pop("ADMIN_PASSWORD", None)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import Role, User
from app.security import hash_password

PASSWORD = "correct-horse-battery"

# By default every test gets a fresh in-memory SQLite database. To run the same tests against a
# real PostgreSQL server (CI does this), point TEST_DATABASE_URL at an EMPTY database, e.g.
#   TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/stockroom_test pytest
# Its tables are dropped and recreated around every test, so never use a database with real data.
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture()
def session_factory():
    if TEST_DATABASE_URL:
        engine = create_engine(TEST_DATABASE_URL)
        Base.metadata.drop_all(engine)
    else:
        engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    if TEST_DATABASE_URL:
        Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def db(session_factory):
    with session_factory() as session:
        yield session


@pytest.fixture()
def client(session_factory):
    def override_get_db():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    # Not used as a context manager on purpose: that would run the real startup hook.
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture()
def make_user(session_factory):
    def _make(username: str, role: Role, password: str = PASSWORD, active: bool = True) -> int:
        with session_factory() as session:
            user = User(
                username=username,
                hashed_password=hash_password(password),
                role=role,
                is_active=active,
            )
            session.add(user)
            session.commit()
            return user.id

    return _make


def login(client: TestClient, username: str, password: str = PASSWORD) -> dict[str, str]:
    response = client.post("/api/auth/token", data={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture()
def admin_headers(client, make_user):
    make_user("admin", Role.admin)
    return login(client, "admin")


@pytest.fixture()
def staff_headers(client, make_user):
    make_user("staff", Role.staff)
    return login(client, "staff")


@pytest.fixture()
def viewer_headers(client, make_user):
    make_user("viewer", Role.viewer)
    return login(client, "viewer")


@pytest.fixture()
def new_item(client, staff_headers):
    """Factory that creates an item through the API (as a staff user) and returns its JSON."""

    def _new(**overrides):
        payload = {
            "sku": "SKU-001",
            "name": "Widget",
            "category": "Hardware",
            "unit_price": "12.50",
            "reorder_level": 5,
            "quantity": 10,
        }
        payload.update(overrides)
        response = client.post("/api/items", json=payload, headers=staff_headers)
        assert response.status_code == 201, response.text
        return response.json()

    return _new
