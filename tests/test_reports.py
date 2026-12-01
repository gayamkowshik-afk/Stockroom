import csv
import io


def test_summary_on_an_empty_database_is_all_zeros(client, viewer_headers):
    body = client.get("/api/reports/summary", headers=viewer_headers).json()
    assert body == {
        "total_items": 0,
        "total_units": 0,
        "total_value": "0.00",
        "low_stock_count": 0,
        "out_of_stock_count": 0,
    }


def _seed(new_item):
    new_item(sku="A", name="A", category="Tools", unit_price="2.50", quantity=10, reorder_level=5)
    new_item(sku="B", name="B", category="Tools", unit_price="10.00", quantity=2, reorder_level=5)
    new_item(sku="C", name="C", category="Paint", unit_price="1.00", quantity=0, reorder_level=1)


def test_summary_numbers(client, viewer_headers, new_item):
    _seed(new_item)
    body = client.get("/api/reports/summary", headers=viewer_headers).json()
    assert body["total_items"] == 3
    assert body["total_units"] == 12
    assert body["total_value"] == "45.00"  # 10*2.50 + 2*10.00 + 0*1.00
    assert body["low_stock_count"] == 2  # B (2 <= 5) and C (0 <= 1)
    assert body["out_of_stock_count"] == 1  # C


def test_summary_ignores_archived_items(client, viewer_headers, admin_headers, new_item):
    _seed(new_item)
    items = client.get("/api/items", headers=admin_headers).json()["items"]
    item_a = next(i for i in items if i["sku"] == "A")
    client.delete(f"/api/items/{item_a['id']}", headers=admin_headers)
    body = client.get("/api/reports/summary", headers=viewer_headers).json()
    assert body["total_items"] == 2
    assert body["total_value"] == "20.00"


def test_by_category_is_grouped_and_sorted_by_value(client, viewer_headers, new_item):
    _seed(new_item)
    rows = client.get("/api/reports/by-category", headers=viewer_headers).json()
    assert rows == [
        {"category": "Tools", "item_count": 2, "units": 12, "value": "45.00"},
        {"category": "Paint", "item_count": 1, "units": 0, "value": "0.00"},
    ]


def test_low_stock_lists_the_most_urgent_first(client, viewer_headers, new_item):
    _seed(new_item)
    items = client.get("/api/reports/low-stock", headers=viewer_headers).json()
    # C is short by 1 (0 vs 1), B by 3 (2 vs 5): the smaller quantity - reorder_level comes first.
    assert [i["sku"] for i in items] == ["B", "C"]


def test_reports_require_login(client):
    for path in ("summary", "by-category", "low-stock", "movements.csv"):
        assert client.get(f"/api/reports/{path}").status_code == 401


def test_csv_export(client, viewer_headers, staff_headers, new_item):
    item = new_item(quantity=10)
    client.post(
        "/api/movements",
        json={"item_id": item["id"], "type": "out", "quantity": 3, "note": "Order, rush"},
        headers=staff_headers,
    )
    response = client.get("/api/reports/movements.csv", headers=viewer_headers)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]

    rows = list(csv.reader(io.StringIO(response.text)))
    assert rows[0] == [
        "timestamp_utc",
        "sku",
        "item",
        "type",
        "change",
        "quantity_after",
        "user",
        "note",
    ]
    newest = rows[1]
    assert newest[0].endswith("+00:00")  # the column is named timestamp_utc, so it must be UTC
    assert newest[1:] == ["SKU-001", "Widget", "out", "-3", "7", "staff", "Order, rush"]
    assert len(rows) == 3  # header + initial stock + the removal


def test_csv_export_neutralises_spreadsheet_formulas(
    client, viewer_headers, staff_headers, new_item
):
    item = new_item(quantity=10)
    client.post(
        "/api/movements",
        json={
            "item_id": item["id"],
            "type": "out",
            "quantity": 1,
            "note": '=HYPERLINK("http://x")',
        },
        headers=staff_headers,
    )
    text = client.get("/api/reports/movements.csv", headers=viewer_headers).text
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[1][-1].startswith("'=")  # the leading quote stops Excel from evaluating it
    assert rows[1][4] == "-1"  # numeric columns are not altered
