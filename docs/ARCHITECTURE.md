# Architecture

Stockroom is a small, server-rendered-free web application: a **FastAPI** JSON API, a
**SQLAlchemy** data layer (SQLite for development, PostgreSQL for production) and a dependency-free
**vanilla JavaScript** single-page UI served by the same process.

```
 Browser (SPA: app/static)
     |  HTTPS, JSON + Bearer token
     v
 FastAPI app (app/main.py) ── security headers middleware, /api/health, static files
     |
     ├── routers/        HTTP only: parse input, check permissions, map errors to status codes
     │     auth · users · items · movements · reports
     ├── deps.py         get_db, get_current_user, role checks
     ├── services.py     business rules that do not depend on HTTP (apply_movement, bootstrap_admin)
     ├── schemas.py      Pydantic models: validation and response shapes
     └── models.py       SQLAlchemy ORM: User, Item, StockMovement
              |
              v
        SQLite (dev / tests)  or  PostgreSQL (production)
```

The rule of thumb: **routers know about HTTP, services know about inventory, models know about
tables.** `apply_movement` is the one function that changes a quantity, and it never touches HTTP.

## Data model

| Table             | Purpose                                              | Notable constraints                                  |
| ----------------- | ---------------------------------------------------- | ---------------------------------------------------- |
| `users`           | Accounts and their role (`admin`, `staff`, `viewer`) | unique `username`                                    |
| `items`           | The catalogue, with the current quantity             | unique `sku`; `CHECK quantity >= 0`, price/reorder `>= 0` |
| `stock_movements` | Append-only ledger of every quantity change          | FK to `items` and `users`; stores `quantity_after`   |

## Design decisions

**Quantity only changes through movements.** `PATCH /api/items/{id}` cannot touch `quantity`; stock
changes via `POST /api/movements` (`in`, `out`, or `adjust` for a stocktake count). Every change is
a ledger row with the signed change and the resulting quantity, so the history can always explain the
current number. A test replays the seeded ledger and checks that it adds up to each item's quantity
and never dips below zero.

**No overselling under concurrency.** The movement endpoint loads the item with
`SELECT ... FOR UPDATE`, so two simultaneous "remove 5" requests on an item with 5 in stock are
serialised: one succeeds, the other gets `409`. This is covered by a test that fires 8 simultaneous
requests at PostgreSQL; removing the lock makes that test fail. SQLite ignores the lock clause but
serialises writers anyway. A database `CHECK (quantity >= 0)` is a second line of defence.

**Money is stored as integer cents.** Floating point cannot represent `0.10` exactly. Prices cross
the API boundary as decimal strings (`"12.50"`) and are converted in `app/money.py`.

**Archive instead of delete.** Deleting an item would orphan its movement history, so
`DELETE /api/items/{id}` (admin only) sets `is_active = false`. Archived items disappear from lists,
reports and movement creation, but their SKU stays reserved.

**Authentication.** Passwords are hashed with bcrypt. Login returns a signed JWT (HS256) that
carries only the username. The user's **role and active flag are read from the database on every
request**, so deactivating a user or changing a role takes effect immediately rather than when the
token expires. Login does one bcrypt comparison even for unknown usernames, so response time does
not reveal which usernames exist. bcrypt only reads the first 72 bytes of a password, so longer
passwords are rejected instead of being silently truncated.

**Roles.**

| Capability                                   | viewer | staff | admin |
| -------------------------------------------- | :----: | :---: | :---: |
| View items, movements, reports, CSV export   |   ✓    |   ✓   |   ✓   |
| Create/edit items, record stock movements    |        |   ✓   |   ✓   |
| Archive items, manage users                  |        |       |   ✓   |

An admin cannot demote or deactivate their own account, which prevents locking everyone out.

**Time is UTC everywhere.** SQLite returns naive datetimes and PostgreSQL returns them in the
session's time zone; `app/timeutil.py` normalises both to UTC. (Running the tests against
PostgreSQL found exactly this bug, which is why CI runs them on both databases.)

**Production safety checks.** With `ENVIRONMENT=production` the app refuses to start if
`SECRET_KEY` is the development default or shorter than 32 characters, or if `ADMIN_PASSWORD` is
still the placeholder. A misconfigured deploy fails loudly instead of running insecurely.

### Front end

The UI is plain JavaScript with no build step and no dependencies. All dynamic text is inserted with
`textContent`, never `innerHTML`, and the server sends a strict `Content-Security-Policy`
(`default-src 'self'`), so user-entered data such as item names and notes cannot inject markup.
The token is kept in `sessionStorage`, which ends with the tab. The trade-off: script running on the
page could read it, which is why the CSP and `textContent` matter. The alternative, an `HttpOnly`
cookie, would trade that for needing CSRF protection.

### Smaller details that matter

- Search escapes `%` and `_`, so searching for `50%` matches literally.
- The CSV export prefixes text cells that start with `= + - @` with a quote, so a malicious note
  such as `=HYPERLINK(...)` is not executed as a formula when opened in Excel.
- Lists are paginated (`skip` / `limit`, at most 100 per page) and return a `total`.
- `GET /api/health` checks the database connection and returns `503` if it is unreachable, which
  suits load-balancer and container health checks.

## Known limitations and next steps

- **No migrations.** Tables are created with `create_all()` at startup, which creates missing tables
  but never alters existing ones. A long-lived deployment should adopt Alembic.
- **No login rate limiting.** Put a reverse proxy rate limit in front, or add a limiter such as
  `slowapi`.
- **No in-app password change.** An admin can set a password via `PATCH /api/users/{id}`
  (see `/docs`), but the UI does not expose it yet.
- **Edits are not audited.** Stock changes are fully recorded; changes to an item's price or name
  are not.
- **Single warehouse.** There is one quantity per item; locations or batches would need a new table.
- **One worker per container.** Startup creates tables and the first admin, which two workers could
  race to do. Scale by running more containers once the schema exists.
