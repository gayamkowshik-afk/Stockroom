from unittest.mock import patch


def test_health_check_reports_ok(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["database"] == "ok"


def test_health_check_reports_503_when_the_database_is_down(client, session_factory):
    from app.database import get_db
    from app.main import app

    class BrokenSession:
        def execute(self, *args, **kwargs):
            raise RuntimeError("database is down")

    def broken_db():
        yield BrokenSession()

    app.dependency_overrides[get_db] = broken_db
    response = client.get("/api/health")
    assert response.status_code == 503
    assert response.json()["status"] == "error"


def test_web_ui_is_served_at_the_root(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Stockroom" in response.text
    assert client.get("/app.js").status_code == 200
    assert client.get("/style.css").status_code == 200


def test_security_headers_are_set(client):
    response = client.get("/")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "default-src 'self'" in response.headers["content-security-policy"]


def test_interactive_docs_are_available_without_the_strict_csp(client):
    response = client.get("/docs")
    assert response.status_code == 200
    assert "content-security-policy" not in response.headers


def test_unknown_api_routes_are_404_not_the_web_ui(client):
    assert client.get("/api/does-not-exist").status_code == 404


def test_protected_endpoints_reject_anonymous_requests(client):
    for path in ("/api/items", "/api/movements", "/api/users", "/api/reports/summary"):
        assert client.get(path).status_code == 401, path


def test_openapi_schema_lists_the_main_routes(client):
    paths = client.get("/openapi.json").json()["paths"]
    for path in ("/api/auth/token", "/api/items", "/api/movements", "/api/reports/summary"):
        assert path in paths


def test_startup_creates_tables_and_bootstraps_the_admin(session_factory):
    """Exercise the real lifespan hook against an in-memory database."""
    from fastapi.testclient import TestClient

    from app.config import Settings
    from app.main import app
    from app.models import User

    settings = Settings(_env_file=None, admin_password="startup-password-1")
    engine = session_factory.kw["bind"]
    with (
        patch("app.main.engine", engine),
        patch("app.main.SessionLocal", session_factory),
        patch("app.main.get_settings", return_value=settings),
        TestClient(app),
    ):
        pass  # entering the context runs startup

    with session_factory() as session:
        assert session.query(User).filter_by(username="admin").one().role.value == "admin"
