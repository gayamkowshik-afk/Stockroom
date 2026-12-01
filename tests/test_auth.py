from datetime import timedelta

from sqlalchemy import select

from app.models import Role, User
from app.security import create_access_token

from .conftest import PASSWORD, login


def test_login_returns_bearer_token(client, make_user):
    make_user("alice", Role.staff)
    response = client.post("/api/auth/token", data={"username": "alice", "password": PASSWORD})
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]


def test_login_is_case_insensitive_for_usernames(client, make_user):
    make_user("alice", Role.staff)
    login(client, "ALICE")


def test_wrong_password_is_rejected(client, make_user):
    make_user("alice", Role.staff)
    response = client.post("/api/auth/token", data={"username": "alice", "password": "nope-nope"})
    assert response.status_code == 401


def test_unknown_user_gets_the_same_error_as_a_wrong_password(client, make_user):
    make_user("alice", Role.staff)
    wrong_password = client.post("/api/auth/token", data={"username": "alice", "password": "x"})
    unknown_user = client.post("/api/auth/token", data={"username": "ghost", "password": "x"})
    assert unknown_user.status_code == wrong_password.status_code == 401
    assert unknown_user.json() == wrong_password.json()


def test_inactive_user_cannot_log_in(client, make_user):
    make_user("bob", Role.staff, active=False)
    response = client.post("/api/auth/token", data={"username": "bob", "password": PASSWORD})
    assert response.status_code == 401


def test_me_requires_a_token(client):
    assert client.get("/api/auth/me").status_code == 401


def test_me_returns_the_current_user_without_secrets(client, staff_headers):
    response = client.get("/api/auth/me", headers=staff_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["username"] == "staff"
    assert body["role"] == "staff"
    assert "password" not in body
    assert "hashed_password" not in body


def test_tampered_token_is_rejected(client, staff_headers):
    token = staff_headers["Authorization"].removeprefix("Bearer ")
    forged = token[:-3] + ("AAA" if not token.endswith("AAA") else "BBB")
    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {forged}"})
    assert response.status_code == 401


def test_expired_token_is_rejected(client, make_user):
    make_user("alice", Role.staff)
    expired = create_access_token("alice", expires_delta=timedelta(seconds=-5))
    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert response.status_code == 401


def test_token_stops_working_when_the_user_is_deactivated(client, make_user, session_factory):
    make_user("alice", Role.staff)
    headers = login(client, "alice")
    assert client.get("/api/auth/me", headers=headers).status_code == 200

    with session_factory() as session:
        user = session.scalar(select(User).where(User.username == "alice"))
        user.is_active = False
        session.commit()

    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_passwords_are_stored_hashed(client, make_user, session_factory):
    make_user("alice", Role.staff)
    with session_factory() as session:
        stored = session.scalar(select(User.hashed_password).where(User.username == "alice"))
    assert stored != PASSWORD
    assert stored.startswith("$2")  # bcrypt
