from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import get_current_user, get_report_service
from app.core.security import VerifiedJwtClaims
from app.schemas.reports import (
    GeneratedReportListResponse,
    GeneratedReportResponse,
    GenerateReportRequest,
    ReportDownloadResponse,
    ReportPreviewResponse,
    ReportType,
)
from app.services.report_service import ReportService

router = APIRouter(tags=["reports"])


@router.post(
    "/reports/preview",
    response_model=ReportPreviewResponse,
    summary="Render a live multi-page PDF preview from authorized case data before saving",
)
async def preview_report(
    payload: GenerateReportRequest,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ReportService = Depends(get_report_service),
) -> ReportPreviewResponse:
    return await service.preview_report(claims, payload)


@router.post(
    "/reports",
    response_model=GeneratedReportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate PDF report and store privately in Supabase Storage",
)
async def generate_report(
    payload: GenerateReportRequest,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ReportService = Depends(get_report_service),
) -> GeneratedReportResponse:
    return await service.generate_report(claims, payload)


@router.get(
    "/reports",
    response_model=GeneratedReportListResponse,
    summary="List authorized generated reports",
)
async def list_reports(
    case_id: UUID | None = Query(default=None),
    report_type: ReportType | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ReportService = Depends(get_report_service),
) -> GeneratedReportListResponse:
    return await service.list_reports(
        claims,
        case_id=case_id,
        report_type=report_type,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/cases/{case_id}/reports",
    response_model=GeneratedReportListResponse,
    summary="List generated reports for a specific case",
)
async def list_case_reports(
    case_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ReportService = Depends(get_report_service),
) -> GeneratedReportListResponse:
    return await service.list_reports(
        claims, case_id=case_id, limit=limit, offset=offset
    )


@router.get(
    "/reports/{report_id}",
    response_model=GeneratedReportResponse,
    summary="Get generated report metadata",
)
async def get_report(
    report_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ReportService = Depends(get_report_service),
) -> GeneratedReportResponse:
    return await service.get_report(claims, report_id=report_id)


@router.get(
    "/reports/{report_id}/preview",
    response_model=ReportPreviewResponse,
    summary="Render PNG page previews of an existing stored PDF report",
)
async def preview_saved_report(
    report_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ReportService = Depends(get_report_service),
) -> ReportPreviewResponse:
    return await service.preview_saved_report(claims, report_id=report_id)


@router.get(
    "/reports/{report_id}/download",
    response_model=ReportDownloadResponse,
    summary="Get a short-lived signed download URL for a generated PDF report",
)
async def download_report(
    report_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ReportService = Depends(get_report_service),
) -> ReportDownloadResponse:
    return await service.create_download_url(claims, report_id=report_id)


@router.delete(
    "/reports/{report_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Delete a generated report and remove its private Storage PDF",
)
async def delete_report(
    report_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ReportService = Depends(get_report_service),
) -> Response:
    await service.delete_report(claims, report_id=report_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
