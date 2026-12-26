from fastapi import APIRouter, Depends, Response, status

from app.api.deps import get_health_service
from app.schemas.health import DatabaseHealthResponse, HealthResponse
from app.services.health_service import HealthService

router = APIRouter(prefix="/health", tags=["Health"])


@router.get(
    "",
    response_model=HealthResponse,
    summary="Backend health status",
)
async def get_health(
    health_service: HealthService = Depends(get_health_service),
) -> HealthResponse:
    return health_service.get_backend_health()


@router.get(
    "/database",
    response_model=DatabaseHealthResponse,
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": DatabaseHealthResponse,
            "description": "Database is not configured, misconfigured, or unavailable.",
        }
    },
    summary="Database connectivity check",
)
async def get_database_health(
    response: Response,
    health_service: HealthService = Depends(get_health_service),
) -> DatabaseHealthResponse:
    result = await health_service.check_database_health()
    if not result.connected:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return result
