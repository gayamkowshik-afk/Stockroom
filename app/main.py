"""FastAPI application: API routers, health check and the static web UI."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from . import __version__
from .config import get_settings
from .database import Base, SessionLocal, engine
from .deps import DB
from .routers import auth, items, movements, reports, users
from .services import bootstrap_admin

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Settings are validated here too, so a misconfigured production deploy fails fast.
    settings = get_settings()
    # create_all() is enough for a small project. For a long-lived production system you would
    # switch to Alembic migrations (see docs/ARCHITECTURE.md).
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        bootstrap_admin(db, settings)
    yield


app = FastAPI(
    title="Stockroom",
    version=__version__,
    description="Inventory management API: items, stock movements, reports and role-based access.",
    lifespan=lifespan,
)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(items.router)
app.include_router(movements.router)
app.include_router(reports.router)

_DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")


@app.middleware("http")
async def security_headers(request: Request, call_next) -> Response:
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if not request.url.path.startswith(_DOCS_PATHS):
        # The UI uses only same-origin scripts and styles, so a strict policy is possible.
        # (The interactive API docs load assets from a CDN, so they are excluded.)
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'",
        )
    return response


@app.get("/api/health", tags=["system"])
def health(db: DB) -> Response:
    """Liveness/readiness probe: confirms the app can reach its database."""
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        logging.getLogger(__name__).exception("Health check failed")
        return JSONResponse(status_code=503, content={"status": "error", "database": "down"})
    return JSONResponse({"status": "ok", "database": "ok", "version": __version__})


# Mounted last so that it never shadows the /api routes.
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="web")
