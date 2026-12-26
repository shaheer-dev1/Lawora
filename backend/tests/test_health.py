import httpx

from app.api.deps import get_health_repository
from app.config.settings import Settings
from app.database.connection import DatabaseCheckResult
from app.main import create_app


class _FakeHealthRepository:
    def __init__(self, result: DatabaseCheckResult) -> None:
        self._result = result

    async def check_database(self) -> DatabaseCheckResult:
        return self._result


async def test_root_returns_app_info(client: httpx.AsyncClient) -> None:
    response = await client.get("/")

    assert response.status_code == 200
    assert "X-Request-ID" in response.headers
    payload = response.json()
    assert payload["name"] == "Lawora"
    assert payload["api_v1_prefix"] == "/api/v1"
    assert payload["status"] == "running"
    assert payload["environment"] == "test"
    assert "timestamp" in payload


async def test_api_v1_health_returns_ok(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/health", headers={"X-Request-ID": "req-123"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "req-123"
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "Lawora"
    assert payload["environment"] == "test"
    assert "timestamp" in payload


async def test_database_health_reports_not_configured_honestly(
    client: httpx.AsyncClient,
) -> None:
    response = await client.get("/api/v1/health/database")

    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "not_configured"
    assert payload["configured"] is False
    assert payload["connected"] is False
    assert payload["driver"] == "asyncpg"
    assert payload["latency_ms"] is None


async def test_database_health_reports_misconfigured_for_invalid_scheme() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url="mysql://user:pass@localhost:3306/db",
    )
    app = create_app(settings=settings)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        response = await ac.get("/api/v1/health/database")

    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "misconfigured"
    assert payload["configured"] is True
    assert payload["connected"] is False
    assert "pass" not in payload["message"]


async def test_database_health_returns_200_when_connected() -> None:
    settings = Settings(_env_file=None, app_env="test")
    app = create_app(settings=settings)
    app.dependency_overrides[get_health_repository] = lambda: _FakeHealthRepository(
        DatabaseCheckResult(
            status="connected",
            configured=True,
            connected=True,
            driver="asyncpg",
            latency_ms=12.4,
            message="Database connectivity check succeeded.",
        )
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        response = await ac.get("/api/v1/health/database")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "connected"
    assert payload["configured"] is True
    assert payload["connected"] is True
    assert payload["latency_ms"] == 12.4


async def test_database_health_returns_503_when_unavailable() -> None:
    settings = Settings(_env_file=None, app_env="test")
    app = create_app(settings=settings)
    app.dependency_overrides[get_health_repository] = lambda: _FakeHealthRepository(
        DatabaseCheckResult(
            status="unavailable",
            configured=True,
            connected=False,
            driver="asyncpg",
            message="Unable to reach the configured database host.",
        )
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        response = await ac.get("/api/v1/health/database")

    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "unavailable"
    assert payload["connected"] is False


async def test_unknown_route_returns_structured_404(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    payload = response.json()
    assert "error" in payload
    assert payload["error"]["code"] == "http_404"
    assert payload["error"]["request_id"]
    assert payload["error"]["timestamp"]


async def test_cors_allows_dev_localhost_flutter_web_origin(
    client: httpx.AsyncClient,
) -> None:
    response = await client.get(
        "/api/v1/health",
        headers={"Origin": "http://localhost:54321"},
    )

    assert response.status_code == 200
    assert (
        response.headers.get("access-control-allow-origin")
        == "http://localhost:54321"
    )
