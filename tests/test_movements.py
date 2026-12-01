import threading

import pytest
from fastapi.testclient import TestClient

from app.main import app

from .conftest import TEST_DATABASE_URL


def _move(client, headers, item_id, type_, quantity, note=""):
    return client.post(
        "/api/movements",
        json={"item_id": item_id, "type": type_, "quantity": quantity, "note": note},
        headers=headers,
    )


def _quantity(client, headers, item_id):
    return client.get(f"/api/items/{item_id}", headers=headers).json()["quantity"]


def test_stock_in_increases_quantity(client, staff_headers, new_item):
    item = new_item(quantity=10)
    response = _move(client, staff_headers, item["id"], "in", 5, note="  delivery  ")
    assert response.status_code == 201
    movement = response.json()
    assert movement["quantity_change"] == 5
    assert movement["quantity_after"] == 15
    assert movement["note"] == "delivery"
    assert movement["item_sku"] == "SKU-001"
    assert _quantity(client, staff_headers, item["id"]) == 15


def test_stock_out_decreases_quantity(client, staff_headers, new_item):
    item = new_item(quantity=10)
    movement = _move(client, staff_headers, item["id"], "out", 4).json()
    assert movement["quantity_change"] == -4
    assert movement["quantity_after"] == 6
    assert _quantity(client, staff_headers, item["id"]) == 6


def test_stock_out_can_empty_the_item_but_not_go_below_zero(client, staff_headers, new_item):
    item = new_item(quantity=3)
    too_much = _move(client, staff_headers, item["id"], "out", 4)
    assert too_much.status_code == 409
    assert "Only 3 in stock" in too_much.json()["detail"]
    assert _quantity(client, staff_headers, item["id"]) == 3  # nothing changed

    assert _move(client, staff_headers, item["id"], "out", 3).status_code == 201
    assert _quantity(client, staff_headers, item["id"]) == 0


def test_failed_movement_is_not_recorded(client, staff_headers, new_item):
    item = new_item(quantity=1)
    _move(client, staff_headers, item["id"], "out", 5)
    page = client.get(f"/api/movements?item_id={item['id']}", headers=staff_headers).json()
    assert page["total"] == 1  # only the initial stock entry


def test_adjustment_sets_the_counted_quantity(client, staff_headers, new_item):
    item = new_item(quantity=10)
    down = _move(client, staff_headers, item["id"], "adjust", 7).json()
    assert (down["quantity_change"], down["quantity_after"]) == (-3, 7)
    up = _move(client, staff_headers, item["id"], "adjust", 12).json()
    assert (up["quantity_change"], up["quantity_after"]) == (5, 12)
    zero = _move(client, staff_headers, item["id"], "adjust", 0)
    assert zero.status_code == 201
    assert _quantity(client, staff_headers, item["id"]) == 0


def test_in_and_out_need_a_positive_quantity(client, staff_headers, new_item):
    item = new_item()
    assert _move(client, staff_headers, item["id"], "in", 0).status_code == 422
    assert _move(client, staff_headers, item["id"], "out", 0).status_code == 422
    assert _move(client, staff_headers, item["id"], "in", -2).status_code == 422


def test_unknown_movement_type_is_rejected(client, staff_headers, new_item):
    item = new_item()
    assert _move(client, staff_headers, item["id"], "teleport", 1).status_code == 422


def test_unknown_item_is_404(client, staff_headers):
    assert _move(client, staff_headers, 12345, "in", 1).status_code == 404


def test_viewers_cannot_record_movements(client, viewer_headers, new_item):
    item = new_item()
    assert _move(client, viewer_headers, item["id"], "in", 1).status_code == 403
    assert client.post("/api/movements", json={}).status_code == 401


def test_history_is_newest_first_and_filterable(client, staff_headers, new_item):
    first = new_item(sku="A", name="A", quantity=10)
    second = new_item(sku="B", name="B", quantity=10)
    _move(client, staff_headers, first["id"], "out", 1, note="first-out")
    _move(client, staff_headers, second["id"], "out", 2, note="second-out")

    everything = client.get("/api/movements", headers=staff_headers).json()
    assert everything["total"] == 4
    assert everything["items"][0]["note"] == "second-out"
    assert everything["items"][1]["note"] == "first-out"

    only_first = client.get(f"/api/movements?item_id={first['id']}", headers=staff_headers).json()
    assert only_first["total"] == 2
    assert all(m["item_id"] == first["id"] for m in only_first["items"])


def test_movement_history_is_paginated(client, staff_headers, new_item):
    item = new_item(quantity=100)
    for _ in range(5):
        _move(client, staff_headers, item["id"], "out", 1)
    page = client.get("/api/movements?limit=2&skip=4", headers=staff_headers).json()
    assert page["total"] == 6
    assert len(page["items"]) == 2


def test_timestamps_are_reported_as_utc(client, staff_headers, new_item):
    item = new_item()
    created = client.get(f"/api/items/{item['id']}", headers=staff_headers).json()["created_at"]
    assert created.endswith("Z") or created.endswith("+00:00")


@pytest.mark.skipif(
    not TEST_DATABASE_URL, reason="row locking needs a real PostgreSQL (set TEST_DATABASE_URL)"
)
def test_simultaneous_stock_out_requests_cannot_oversell(
    client, staff_headers, new_item, session_factory
):
    """8 clients each try to remove all 5 units at the same moment: exactly one may win."""
    item = new_item(quantity=5)
    attempts = 8
    start_together = threading.Barrier(attempts)
    statuses: list[int] = []

    def worker() -> None:
        own_client = TestClient(app)  # same app (and database override), its own connection
        start_together.wait()
        response = own_client.post(
            "/api/movements",
            json={"item_id": item["id"], "type": "out", "quantity": 5},
            headers=staff_headers,
        )
        statuses.append(response.status_code)

    threads = [threading.Thread(target=worker) for _ in range(attempts)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert sorted(statuses) == [201] + [409] * (attempts - 1)
    assert _quantity(client, staff_headers, item["id"]) == 0
    ledger = client.get(f"/api/movements?item_id={item['id']}", headers=staff_headers).json()
    assert ledger["total"] == 2  # initial stock + the single successful removal
