from uuid import UUID

from app.database.connection import DatabaseManager
from app.repositories.workspace_repository import (
    BootstrapWorkspaceResult,
    WorkspaceRepository,
)


class OnboardingService:
    """Idempotent workspace onboarding service (wired to HTTP routes in Phase 2C)."""

    def __init__(
        self,
        db_manager: DatabaseManager,
        workspace_repository: WorkspaceRepository | None = None,
    ) -> None:
        self._db_manager = db_manager
        self._workspace_repository = workspace_repository or WorkspaceRepository()

    async def bootstrap_user_workspace(
        self,
        *,
        user_id: UUID,
        email: str,
        full_name: str,
        timezone: str = "Asia/Karachi",
    ) -> BootstrapWorkspaceResult:
        async with self._db_manager.system_transaction() as conn:
            return await self._workspace_repository.bootstrap_personal_workspace(
                conn,
                user_id=user_id,
                email=email,
                full_name=full_name,
                timezone=timezone,
            )
