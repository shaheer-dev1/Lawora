from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import get_case_management_service, get_current_user
from app.core.security import VerifiedJwtClaims
from app.schemas.case_management import (
    CaseCreateRequest,
    CaseDetailResponse,
    CaseEventCreateRequest,
    CaseEventResponse,
    CaseListResponse,
    CasePartyCreateRequest,
    CasePartyResponse,
    CasePriority,
    CaseStatus,
    CaseSummaryResponse,
    CaseUpdateRequest,
)
from app.services.case_management_service import CaseManagementService

router = APIRouter(prefix="/cases", tags=["Cases"])


@router.get("", response_model=CaseListResponse, summary="List and filter cases")
async def list_cases(
    firm_id: UUID | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    status_filter: CaseStatus | None = Query(default=None, alias="status"),
    priority: CasePriority | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: CaseManagementService = Depends(get_case_management_service),
) -> CaseListResponse:
    return await service.list_cases(
        claims,
        firm_id=firm_id,
        search=search,
        status_filter=status_filter,
        priority=priority,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=CaseDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a case (optionally creating its client atomically)",
)
async def create_case(
    payload: CaseCreateRequest,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: CaseManagementService = Depends(get_case_management_service),
) -> CaseDetailResponse:
    return await service.create_case(claims, payload)


@router.get(
    "/{case_id}",
    response_model=CaseDetailResponse,
    summary="Get case details including client, parties, and timeline events",
)
async def get_case(
    case_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: CaseManagementService = Depends(get_case_management_service),
) -> CaseDetailResponse:
    return await service.get_case_detail(claims, case_id=case_id)


@router.patch(
    "/{case_id}",
    response_model=CaseSummaryResponse,
    summary="Update a case",
)
async def update_case(
    case_id: UUID,
    payload: CaseUpdateRequest,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: CaseManagementService = Depends(get_case_management_service),
) -> CaseSummaryResponse:
    return await service.update_case(claims, case_id=case_id, payload=payload)


@router.delete(
    "/{case_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a case",
)
async def delete_case(
    case_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: CaseManagementService = Depends(get_case_management_service),
) -> Response:
    await service.delete_case(claims, case_id=case_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{case_id}/parties",
    response_model=CasePartyResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a party to a case",
)
async def add_case_party(
    case_id: UUID,
    payload: CasePartyCreateRequest,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: CaseManagementService = Depends(get_case_management_service),
) -> CasePartyResponse:
    return await service.add_case_party(claims, case_id=case_id, payload=payload)


@router.delete(
    "/{case_id}/parties/{party_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a party from a case",
)
async def delete_case_party(
    case_id: UUID,
    party_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: CaseManagementService = Depends(get_case_management_service),
) -> Response:
    await service.delete_case_party(claims, case_id=case_id, party_id=party_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{case_id}/events",
    response_model=CaseEventResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a timeline event to a case",
)
async def add_case_event(
    case_id: UUID,
    payload: CaseEventCreateRequest,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: CaseManagementService = Depends(get_case_management_service),
) -> CaseEventResponse:
    return await service.add_case_event(claims, case_id=case_id, payload=payload)
