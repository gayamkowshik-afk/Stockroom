# Stockroom
 
[![CI](https://github.com/gayamkowshik-afk/Inventory-Management-System/actions/workflows/ci.yml/badge.svg)](https://github.com/gayamkowshik-afk/Inventory-Management-System/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)
 
An inventory management system with a REST API and a web interface. Track items, record every stock
movement in an audit ledger, spot what needs restocking, and control who can do what with
role-based access.
 
## Live demo
 
**https://inventory-management-system-1-57vc.onrender.com**
 
Please note before you try it:
 
- **Sign-in needs an account.** The app is private by default. An admin has to create your account and give you a role (`viewer`, `staff` or `admin`) before you can log in and see any data. To try it, contact me through my [GitHub profile](https://github.com/gayamkowshik-afk) and I'll set one up.
- **There is no data at first.** The database starts empty. Once you are signed in, add items under **Items > New item**, then record stock under **Stock movements**, and the dashboard fills in.
- **The first load can be slow.** The demo runs on a free hosting plan that sleeps when idle, so the first visit may take around 30 seconds.
![Dashboard](docs/screenshots/dashboard.png)
 
## Features
 
- **Items:** create, edit, search, filter by category or low stock, and archive. Prices are stored as exact integer cents.
- **Stock movements:** record stock `in`, `out` or a stocktake `adjust`. Every change is written to an append-only ledger with who did it and the resulting quantity.
- **No overselling:** concurrent "remove stock" requests are serialised with row locking, so stock can never go below zero. A test fires 8 simultaneous requests at PostgreSQL to prove it.
- **Dashboard:** item and unit counts, stock value, low and out-of-stock alerts, value by category.
- **Roles:** `viewer` (read-only), `staff` (edit items, move stock) and `admin` (also archive items and manage users).
- **CSV export** of the movement history, protected against spreadsheet formula injection.
- **Secure by default:** bcrypt passwords, signed login tokens, permissions re-checked against the database on every request, strict Content-Security-Policy, and a production mode that refuses to start with insecure settings.
- **Works on a phone**, and follows your system light or dark theme.
| Move stock | Movement history |
| :---: | :---: |
| ![Move stock dialog](docs/screenshots/move-stock.png) | ![Stock movements](docs/screenshots/movements.png) |
 
## Tech stack
 
| Layer     | Technology                                                       |
| --------- | ---------------------------------------------------------------- |
| API       | Python 3.11+, [FastAPI](https://fastapi.tiangolo.com/), Pydantic |
| Database  | SQLAlchemy 2 ORM; SQLite for development, PostgreSQL for production |
| Auth      | bcrypt password hashing, JWT bearer tokens                       |
| Front end | Vanilla JavaScript single-page app (no build step, no dependencies) |
| Quality   | pytest (90 tests, 95% coverage), Ruff, GitHub Actions CI         |
| Packaging | Docker and Docker Compose                                        |
 
## Quick start
 
You need Python 3.11 or newer.
 
```bash
git clone https://github.com/gayamkowshik-afk/Inventory-Management-System.git
cd Inventory-Management-System
 
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
 
python -m app.seed                 # load demo data (development only)
uvicorn app.main:app --reload
```
 
Open <http://localhost:8000> and sign in with a demo account (password `demo-password-123`):
 
| Username | Role   | Can do                                          |
| -------- | ------ | ----------------------------------------------- |
| `admin`  | admin  | everything, including managing users            |
| `staff`  | staff  | edit items and record stock movements           |
| `viewer` | viewer | look, but not change anything                   |
 
Interactive API documentation is at <http://localhost:8000/docs>.
 
> The demo accounts share a published password. They are for local development only; the seed
> command refuses to run when `ENVIRONMENT=production`.
 
### Run with Docker (app + PostgreSQL)
 
```bash
cp .env.example .env
# edit .env: set SECRET_KEY, ADMIN_PASSWORD and POSTGRES_PASSWORD
docker compose up --build
```
 
Then open <http://localhost:8000> and sign in as `admin` with your `ADMIN_PASSWORD`.
See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for production hosting, HTTPS and backups.
 
## Running the tests
 
```bash
pytest                              # fast: in-memory SQLite
pytest --cov=app --cov-report=term-missing
ruff check . && ruff format --check .
```
 
To run the same suite against a real PostgreSQL server (CI does this too), point
`TEST_DATABASE_URL` at an **empty** database. Its tables are dropped around every test.
 
```bash
TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/stockroom_test pytest
```
 
That mode also enables the concurrency test, which needs real row locking. Running the suite on
both databases has already paid off: it caught a time-zone bug that SQLite hid.
 
## Project structure
 
```
app/
  main.py          application setup, security headers, health check, static files
  config.py        settings from environment variables, production safety checks
  models.py        User, Item, StockMovement (SQLAlchemy)
  schemas.py       request/response validation (Pydantic)
  services.py      business rules: apply_movement, bootstrap_admin
  security.py      password hashing and tokens
  deps.py          authentication and role checks
  routers/         auth, users, items, movements, reports
  static/          the web UI (index.html, app.js, style.css)
  seed.py          demo data
tests/             pytest suite
docs/              ARCHITECTURE.md, API.md, DEPLOYMENT.md, screenshots
Dockerfile · docker-compose.yml · .github/workflows/ci.yml
```
 
## Documentation
 
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): how it is built and why, plus known limitations
- [docs/API.md](docs/API.md): endpoints, examples with `curl`, error codes
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md): configuration, Docker, hosting, backups
## Customising
 
- **Currency:** prices are displayed in US dollars. Change the `CURRENCY` constant at the top of
  `app/static/app.js` (for example to `"INR"` or `"EUR"`).
- **Settings:** every option is an environment variable; see `.env.example`.
## Limitations
 
This is a learning and portfolio project, not a finished product. In particular there are no
database migrations yet (tables are created at startup), no login rate limiting, no in-app password
change page, and no audit trail for item edits. The full list is in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#known-limitations-and-next-steps).
 
## License
 
MIT. See [LICENSE](LICENSE).
