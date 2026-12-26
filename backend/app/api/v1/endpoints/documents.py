from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status

from app.api.deps import get_app_settings, get_current_user, get_document_service
from app.config.settings import Settings
from app.core.security import VerifiedJwtClaims
from app.schemas.documents import (
    AnalyzeDocumentRequest,
    DocumentAnalysisResponse,
    DocumentCategory,
    DocumentDetailResponse,
    DocumentDownloadResponse,
    DocumentListResponse,
    DocumentSummaryResponse,
    DocumentVisibility,
)
from app.services.document_service import DocumentService

router = APIRouter(tags=["documents"])


@router.get(
    "/cases/{case_id}/documents",
    response_model=DocumentListResponse,
    summary="List documents attached to a case",
)
async def list_case_documents(
    case_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
) -> DocumentListResponse:
    return await service.list_case_documents(claims, case_id=case_id)


@router.post(
    "/cases/{case_id}/documents",
    response_model=DocumentSummaryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a PDF document to a case",
)
async def upload_case_document(
    case_id: UUID,
    file: UploadFile = File(...),
    document_category: DocumentCategory = Form(default="other"),
    visibility: DocumentVisibility = Form(default="firm"),
    claims: VerifiedJwtClaims = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    service: DocumentService = Depends(get_document_service),
) -> DocumentSummaryResponse:
    # Read at most max_size + 1 so oversized payloads are rejected without unbounded buffering.
    content = await file.read(settings.document_max_size_bytes + 1)
    return await service.upload_document(
        claims,
        case_id=case_id,
        filename=file.filename,
        content_bytes=content,
        document_category=document_category,
        visibility=visibility,
    )


@router.get(
    "/documents/{document_id}",
    response_model=DocumentDetailResponse,
    summary="Get document details, analyses, and extracted entities",
)
async def get_document_detail(
    document_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
) -> DocumentDetailResponse:
    return await service.get_document_detail(claims, document_id=document_id)


@router.get(
    "/documents/{document_id}/download",
    response_model=DocumentDownloadResponse,
    summary="Get a short-lived signed download URL for an authorized document",
)
async def download_document(
    document_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
) -> DocumentDownloadResponse:
    return await service.create_download_url(claims, document_id=document_id)


@router.post(
    "/documents/{document_id}/analyze",
    response_model=DocumentAnalysisResponse,
    summary="Analyze a document with Gemini (returns cached result unless force=true)",
)
async def analyze_document(
    document_id: UUID,
    payload: AnalyzeDocumentRequest | None = None,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
) -> DocumentAnalysisResponse:
    req = payload or AnalyzeDocumentRequest()
    return await service.analyze_document(
        claims,
        document_id=document_id,
        analysis_type=req.analysis_type,
        force=req.force,
    )


@router.delete(
    "/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a document and its private Storage object",
)
async def delete_document(
    document_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
) -> Response:
    await service.delete_document(claims, document_id=document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
