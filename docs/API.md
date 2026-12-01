# API reference

The running app serves interactive documentation at **`/docs`** (Swagger UI) and **`/redoc`**, and
the machine-readable schema at **`/openapi.json`**. This page is a quick overview with examples.

All endpoints except `POST /api/auth/token` and `GET /api/health` require a Bearer token.

## Quick start with curl

```bash
BASE=http://localhost:8000

# 1. Log in (form-encoded, as OAuth2 requires). The response contains the token.
TOKEN=$(curl -s -X POST $BASE/api/auth/token \
  -d "username=admin" -d "password=YOUR_PASSWORD" | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

# 2. Create an item with 25 units of initial stock.
curl -s -X POST $BASE/api/items \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"sku":"EL-9001","name":"USB-C Cable","category":"Electronics","unit_price":"6.99","reorder_level":10,"quantity":25}'

# 3. Remove 3 units (item id 1).
curl -s -X POST $BASE/api/movements \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"item_id":1,"type":"out","quantity":3,"note":"Order #1042"}'

# 4. See the dashboard numbers.
curl -s $BASE/api/reports/summary -H "Authorization: Bearer $TOKEN"
```

## Endpoints

| Method | Path                         | Minimum role | Description                                           |
| ------ | ---------------------------- | ------------ | ----------------------------------------------------- |
| POST   | `/api/auth/token`            | none         | Log in (form fields `username`, `password`)           |
| GET    | `/api/auth/me`               | any user     | The signed-in user                                    |
| GET    | `/api/users`                 | admin        | List users                                            |
| POST   | `/api/users`                 | admin        | Create a user (`username`, `password`, `role`)        |
| PATCH  | `/api/users/{id}`            | admin        | Change `role`, `is_active` or `password`              |
| GET    | `/api/items`                 | any user     | List items: `search`, `category`, `low_stock`, `skip`, `limit` |
| GET    | `/api/items/categories`      | any user     | Distinct categories of active items                   |
| GET    | `/api/items/{id}`            | any user     | One item                                              |
| POST   | `/api/items`                 | staff        | Create an item (optional initial `quantity`)          |
| PATCH  | `/api/items/{id}`            | staff        | Edit item details (not the quantity)                  |
| DELETE | `/api/items/{id}`            | admin        | Archive an item (history is kept)                     |
| POST   | `/api/movements`             | staff        | Record stock `in`, `out` or `adjust`                  |
| GET    | `/api/movements`             | any user     | Movement history, newest first (`item_id`, `skip`, `limit`) |
| GET    | `/api/reports/summary`       | any user     | Totals: items, units, stock value, low and out of stock |
| GET    | `/api/reports/by-category`   | any user     | Items, units and value per category                   |
| GET    | `/api/reports/low-stock`     | any user     | Items at or below their reorder level, most urgent first |
| GET    | `/api/reports/movements.csv` | any user     | CSV export of the latest 10,000 movements             |
| GET    | `/api/health`                | none         | Liveness check including the database                 |

## Movement types

| `type`   | `quantity` means                    | Effect                                                 |
| -------- | ----------------------------------- | ------------------------------------------------------ |
| `in`     | units received (at least 1)         | quantity increases                                     |
| `out`    | units removed (at least 1)          | quantity decreases; `409` if there is not enough stock |
| `adjust` | the **counted total** (0 or more)   | quantity is set to that number (a stocktake correction) |

## Conventions

- **Pagination.** List endpoints return `{"items": [...], "total": 42, "skip": 0, "limit": 20}`.
- **Prices** are decimal strings with at most two decimal places, e.g. `"12.50"`.
- **Timestamps** are ISO 8601 in UTC, e.g. `2026-12-01T07:23:24+00:00`.
- **Normalisation.** SKUs are trimmed and upper-cased; usernames are trimmed and lower-cased.

## Errors

Errors are JSON: `{"detail": "..."}`. Validation errors (`422`) carry a list of the offending fields.

| Status | Meaning                                                                                  |
| ------ | ---------------------------------------------------------------------------------------- |
| 401    | Missing, invalid or expired token, or wrong username/password                            |
| 403    | Signed in, but your role is not allowed to do this                                       |
| 404    | The item or user does not exist (archived items count as missing)                        |
| 409    | Conflict: duplicate SKU or username, or removing more stock than exists                  |
| 422    | The request body or query parameters failed validation                                   |
| 503    | `/api/health` only: the database cannot be reached                                       |
