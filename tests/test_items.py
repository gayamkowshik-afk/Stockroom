def test_staff_can_create_an_item(client, staff_headers):
    response = client.post(
        "/api/items",
        json={"sku": " ab-1 ", "name": "Bolt", "unit_price": "0.35", "quantity": 100},
        headers=staff_headers,
    )
    assert response.status_code == 201
    item = response.json()
    assert item["sku"] == "AB-1"  # trimmed and upper-cased
    assert item["unit_price"] == "0.35"
    assert item["quantity"] == 100
    assert item["category"] == "General"
    assert item["low_stock"] is False


def test_initial_quantity_is_recorded_as_a_movement(client, staff_headers, new_item):
    item = new_item(quantity=25)
    movements = client.get(f"/api/movements?item_id={item['id']}", headers=staff_headers).json()
    assert movements["total"] == 1
    entry = movements["items"][0]
    assert entry["type"] == "in"
    assert entry["quantity_change"] == 25
    assert entry["quantity_after"] == 25
    assert entry["note"] == "Initial stock"
    assert entry["username"] == "staff"


def test_zero_initial_quantity_creates_no_movement(client, staff_headers, new_item):
    item = new_item(quantity=0)
    movements = client.get(f"/api/movements?item_id={item['id']}", headers=staff_headers).json()
    assert movements["total"] == 0


def test_anonymous_and_viewer_cannot_create_items(client, viewer_headers):
    payload = {"sku": "X-1", "name": "Nope", "unit_price": "1.00"}
    assert client.post("/api/items", json=payload).status_code == 401
    assert client.post("/api/items", json=payload, headers=viewer_headers).status_code == 403


def test_viewer_can_read_items(client, new_item, viewer_headers):
    new_item()
    response = client.get("/api/items", headers=viewer_headers)
    assert response.status_code == 200
    assert response.json()["total"] == 1


def test_sku_must_be_unique_ignoring_case(client, staff_headers, new_item):
    new_item(sku="DUP-1")
    response = client.post(
        "/api/items",
        json={"sku": "dup-1", "name": "Other", "unit_price": "1.00"},
        headers=staff_headers,
    )
    assert response.status_code == 409


def test_invalid_payloads_are_rejected(client, staff_headers):
    bad_payloads = [
        {"sku": "A", "name": "Negative price", "unit_price": "-1"},
        {"sku": "A", "name": "Three decimals", "unit_price": "1.005"},
        {"sku": "A", "name": "", "unit_price": "1"},
        {"sku": "bad sku!", "name": "Spaces", "unit_price": "1"},
        {"sku": "A", "name": "Negative stock", "unit_price": "1", "quantity": -1},
        {"sku": "A", "name": "Negative reorder", "unit_price": "1", "reorder_level": -1},
    ]
    for payload in bad_payloads:
        response = client.post("/api/items", json=payload, headers=staff_headers)
        assert response.status_code == 422, payload


def test_list_is_paginated_and_sorted_by_name(client, staff_headers, new_item):
    for i in range(5):
        new_item(sku=f"S-{i}", name=f"Item {i}")
    page = client.get("/api/items?limit=2&skip=2", headers=staff_headers).json()
    assert page["total"] == 5
    assert page["skip"] == 2
    assert [i["name"] for i in page["items"]] == ["Item 2", "Item 3"]


def test_search_matches_name_or_sku_case_insensitively(client, staff_headers, new_item):
    new_item(sku="HAM-1", name="Claw hammer")
    new_item(sku="SAW-1", name="Hand saw")
    by_name = client.get("/api/items?search=HAMMER", headers=staff_headers).json()
    by_sku = client.get("/api/items?search=saw-1", headers=staff_headers).json()
    assert [i["sku"] for i in by_name["items"]] == ["HAM-1"]
    assert [i["sku"] for i in by_sku["items"]] == ["SAW-1"]


def test_search_wildcards_are_matched_literally(client, staff_headers, new_item):
    new_item(sku="P-1", name="50% off sticker")
    new_item(sku="P-2", name="Plain sticker")
    percent = client.get("/api/items?search=%25", headers=staff_headers).json()  # "%"
    underscore = client.get("/api/items?search=_", headers=staff_headers).json()
    assert [i["sku"] for i in percent["items"]] == ["P-1"]
    assert underscore["total"] == 0


def test_filter_by_category_and_low_stock(client, staff_headers, new_item):
    new_item(sku="A", name="A", category="Tools", quantity=50, reorder_level=5)
    new_item(sku="B", name="B", category="Tools", quantity=2, reorder_level=5)
    new_item(sku="C", name="C", category="Paint", quantity=1, reorder_level=5)
    tools = client.get("/api/items?category=Tools", headers=staff_headers).json()
    low = client.get("/api/items?low_stock=true", headers=staff_headers).json()
    assert tools["total"] == 2
    assert sorted(i["sku"] for i in low["items"]) == ["B", "C"]
    assert all(i["low_stock"] for i in low["items"])


def test_categories_endpoint_is_distinct_and_sorted(client, staff_headers, new_item):
    new_item(sku="A", category="Tools")
    new_item(sku="B", category="Paint")
    new_item(sku="C", category="Tools")
    assert client.get("/api/items/categories", headers=staff_headers).json() == ["Paint", "Tools"]


def test_get_item_and_missing_item(client, staff_headers, new_item):
    item = new_item()
    assert client.get(f"/api/items/{item['id']}", headers=staff_headers).json()["sku"] == "SKU-001"
    assert client.get("/api/items/9999", headers=staff_headers).status_code == 404


def test_update_changes_fields_but_never_quantity(client, staff_headers, new_item):
    item = new_item(quantity=10)
    response = client.patch(
        f"/api/items/{item['id']}",
        json={"name": "Better widget", "unit_price": "19.99", "quantity": 9999},
        headers=staff_headers,
    )
    assert response.status_code == 200
    updated = response.json()
    assert updated["name"] == "Better widget"
    assert updated["unit_price"] == "19.99"
    assert updated["quantity"] == 10  # unchanged: stock only moves via /api/movements


def test_update_to_a_taken_sku_is_a_conflict(client, staff_headers, new_item):
    new_item(sku="ONE")
    other = new_item(sku="TWO")
    response = client.patch(f"/api/items/{other['id']}", json={"sku": "one"}, headers=staff_headers)
    assert response.status_code == 409


def test_update_keeping_the_same_sku_is_fine(client, staff_headers, new_item):
    item = new_item(sku="ONE")
    response = client.patch(
        f"/api/items/{item['id']}", json={"sku": "one", "name": "Renamed"}, headers=staff_headers
    )
    assert response.status_code == 200


def test_viewer_cannot_update(client, new_item, viewer_headers):
    item = new_item()
    response = client.patch(f"/api/items/{item['id']}", json={"name": "x"}, headers=viewer_headers)
    assert response.status_code == 403


def test_only_admins_can_archive_and_archived_items_disappear(
    client, staff_headers, admin_headers, new_item
):
    item = new_item()
    assert client.delete(f"/api/items/{item['id']}", headers=staff_headers).status_code == 403
    assert client.delete(f"/api/items/{item['id']}", headers=admin_headers).status_code == 204

    assert client.get(f"/api/items/{item['id']}", headers=admin_headers).status_code == 404
    assert client.get("/api/items", headers=admin_headers).json()["total"] == 0
    # Stock can no longer be moved on an archived item.
    move = client.post(
        "/api/movements",
        json={"item_id": item["id"], "type": "in", "quantity": 1},
        headers=admin_headers,
    )
    assert move.status_code == 404


def test_archived_sku_cannot_be_reused(client, staff_headers, admin_headers, new_item):
    item = new_item(sku="OLD-1")
    client.delete(f"/api/items/{item['id']}", headers=admin_headers)
    response = client.post(
        "/api/items",
        json={"sku": "OLD-1", "name": "Again", "unit_price": "1"},
        headers=staff_headers,
    )
    assert response.status_code == 409
