from app.config.settings import Settings
from app.repositories.health_repository import HealthRepository
from app.schemas.common import AppInfoResponse
from app.schemas.health import DatabaseHealthResponse, HealthResponse
from app.utils.time import utc_now


class HealthService:
    """Coordinates application info and health check operations."""

    def __init__(
        self,
        settings: Settings,
        health_repository: HealthRepository,
    ) -> None:
        self._settings = settings
        self._health_repository = health_repository

    def get_app_info(self) -> AppInfoResponse:
        return AppInfoResponse(
            name=self._settings.app_name,
            version=self._settings.app_version,
            environment=self._settings.app_env,
            api_v1_prefix=self._settings.api_v1_prefix,
            docs_url="/docs" if self._settings.debug else None,
            status="running",
            timestamp=utc_now(),
        )

    def get_backend_health(self) -> HealthResponse:
        return HealthResponse(
            status="ok",
            service=self._settings.app_name,
            version=self._settings.app_version,
            environment=self._settings.app_env,
            timestamp=utc_now(),
        )

    async def check_database_health(self) -> DatabaseHealthResponse:
        result = await self._health_repository.check_database()
        return DatabaseHealthResponse(
            status=result.status,
            configured=result.configured,
            connected=result.connected,
            driver=result.driver,
            latency_ms=result.latency_ms,
            message=result.message,
            timestamp=utc_now(),
        )
