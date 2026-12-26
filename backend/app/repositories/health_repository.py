from app.database.connection import DatabaseCheckResult, DatabaseManager


class HealthRepository:
    """Repository boundary for infrastructure health checks."""

    def __init__(self, db_manager: DatabaseManager) -> None:
        self._db_manager = db_manager

    async def check_database(self) -> DatabaseCheckResult:
        return await self._db_manager.ping()
