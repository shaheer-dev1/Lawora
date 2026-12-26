from fastapi import APIRouter

from app.api.v1.endpoints import (
    agents,
    auth,
    cases,
    clients,
    documents,
    health,
    legal_research,
    reports,
    schedule,
    workspaces,
)

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(auth.router)
api_v1_router.include_router(workspaces.router)
api_v1_router.include_router(clients.router)
api_v1_router.include_router(cases.router)
api_v1_router.include_router(documents.router)
api_v1_router.include_router(schedule.router)
api_v1_router.include_router(agents.router)
api_v1_router.include_router(legal_research.router)
api_v1_router.include_router(reports.router)
