from .conftest import login


def test_admin_can_create_and_list_users(client, admin_headers):
    created = client.post(
        "/api/users",
        json={"username": "  Carol ", "password": "a-long-password", "role": "staff"},
        headers=admin_headers,
    )
    assert created.status_code == 201
    assert created.json()["username"] == "carol"  # trimmed and lower-cased
    assert created.json()["role"] == "staff"

    usernames = [u["username"] for u in client.get("/api/users", headers=admin_headers).json()]
    assert usernames == ["admin", "carol"]

    # The new account can actually log in.
    login(client, "carol", "a-long-password")


def test_duplicate_username_is_a_conflict(client, admin_headers):
    payload = {"username": "carol", "password": "a-long-password"}
    assert client.post("/api/users", json=payload, headers=admin_headers).status_code == 201
    assert client.post("/api/users", json=payload, headers=admin_headers).status_code == 409


def test_short_password_is_rejected(client, admin_headers):
    response = client.post(
        "/api/users", json={"username": "carol", "password": "short"}, headers=admin_headers
    )
    assert response.status_code == 422


def test_password_over_bcrypt_limit_is_rejected(client, admin_headers):
    # 30 characters but 90 bytes: bcrypt would silently truncate this, so we refuse it.
    response = client.post(
        "/api/users",
        json={"username": "carol", "password": "€" * 30},
        headers=admin_headers,
    )
    assert response.status_code == 422


def test_invalid_username_characters_are_rejected(client, admin_headers):
    response = client.post(
        "/api/users",
        json={"username": "bad name!", "password": "a-long-password"},
        headers=admin_headers,
    )
    assert response.status_code == 422


def test_non_admins_cannot_manage_users(client, staff_headers, viewer_headers):
    for headers in (staff_headers, viewer_headers):
        assert client.get("/api/users", headers=headers).status_code == 403
        response = client.post(
            "/api/users",
            json={"username": "carol", "password": "a-long-password"},
            headers=headers,
        )
        assert response.status_code == 403


def test_admin_can_change_role_and_deactivate_another_user(client, admin_headers, make_user):
    from app.models import Role

    user_id = make_user("dave", Role.viewer)
    promoted = client.patch(f"/api/users/{user_id}", json={"role": "staff"}, headers=admin_headers)
    assert promoted.status_code == 200
    assert promoted.json()["role"] == "staff"

    disabled = client.patch(
        f"/api/users/{user_id}", json={"is_active": False}, headers=admin_headers
    )
    assert disabled.json()["is_active"] is False


def test_admin_cannot_demote_or_deactivate_themselves(client, admin_headers):
    me = client.get("/api/auth/me", headers=admin_headers).json()
    demote = client.patch(f"/api/users/{me['id']}", json={"role": "viewer"}, headers=admin_headers)
    deactivate = client.patch(
        f"/api/users/{me['id']}", json={"is_active": False}, headers=admin_headers
    )
    assert demote.status_code == 400
    assert deactivate.status_code == 400


def test_updating_a_missing_user_is_404(client, admin_headers):
    response = client.patch("/api/users/999", json={"role": "staff"}, headers=admin_headers)
    assert response.status_code == 404
