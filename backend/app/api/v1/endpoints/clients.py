from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import get_case_management_service, get_current_user
from app.core.security import VerifiedJwtClaims
from app.schemas.case_management import (
    ClientCreateRequest,
    ClientListResponse,
    ClientResponse,
    ClientUpdateRequest,
)
from app.services.case_management_service import CaseManagementService

router = APIRouter(prefix="/clients", tags=["Clients"])


@router.get("", response_model=ClientListResponse, summary="List clients")
async def list_clients(
    firm_id: UUID | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    include_archived: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: CaseManagementService = Depends(get_case_management_service),
) -> ClientListResponse:
    return await service.list_clients(
        claims,
        firm_id=firm_id,
        search=search,
        include_archived=include_archived,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=ClientResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a client",
)
async def create_client(
    payload: ClientCreateRequest,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: CaseManagementService = Depends(get_case_management_service),
) -> ClientResponse:
    return await service.create_client(claims, payload)


@router.get(
    "/{client_id}",
    response_model=ClientResponse,
    summary="Get client details",
)
async def get_client(
    client_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: CaseManagementService = Depends(get_case_management_service),
) -> ClientResponse:
    return await service.get_client(claims, client_id=client_id)


@router.patch(
    "/{client_id}",
    response_model=ClientResponse,
    summary="Update a client",
)
async def update_client(
    client_id: UUID,
    payload: ClientUpdateRequest,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: CaseManagementService = Depends(get_case_management_service),
) -> ClientResponse:
    return await service.update_client(claims, client_id=client_id, payload=payload)


@router.delete(
    "/{client_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a client",
)
async def delete_client(
    client_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: CaseManagementService = Depends(get_case_management_service),
) -> Response:
    await service.delete_client(claims, client_id=client_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
