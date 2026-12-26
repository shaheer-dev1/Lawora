from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status

from app.api.deps import (
    get_app_settings,
    get_current_user,
    get_legal_research_service,
)
from app.config.settings import Settings
from app.core.security import VerifiedJwtClaims
from app.schemas.legal_research import (
    CreateFirmLegalDocumentRequest,
    LegalAuthorityLevel,
    LegalDocumentDetailResponse,
    LegalDocumentDownloadResponse,
    LegalDocumentListResponse,
    LegalRagQueryRequest,
    LegalRagResponse,
    LegalResearchSessionDetail,
    LegalResearchSessionListResponse,
    LegalSourceListResponse,
    LegalSourceType,
)
from app.services.legal_research_service import LegalResearchService

router = APIRouter(prefix="/legal-research", tags=["legal-research"])


@router.get("/sources", response_model=LegalSourceListResponse)
async def list_legal_sources(
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: LegalResearchService = Depends(get_legal_research_service),
) -> LegalSourceListResponse:
    return await service.list_sources(claims)


@router.get("/documents", response_model=LegalDocumentListResponse)
async def list_legal_documents(
    q: str | None = Query(default=None, max_length=200),
    source_type: LegalSourceType | None = Query(default=None),
    jurisdiction: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=100),
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: LegalResearchService = Depends(get_legal_research_service),
) -> LegalDocumentListResponse:
    return await service.list_documents(
        claims,
        query=q,
        source_type=source_type,
        jurisdiction=jurisdiction,
        limit=limit,
    )


@router.get("/documents/{document_id}", response_model=LegalDocumentDetailResponse)
async def get_legal_document_detail(
    document_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: LegalResearchService = Depends(get_legal_research_service),
) -> LegalDocumentDetailResponse:
    return await service.get_document_detail(claims, document_id=document_id)


@router.get(
    "/documents/{document_id}/download",
    response_model=LegalDocumentDownloadResponse,
)
async def download_legal_document(
    document_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: LegalResearchService = Depends(get_legal_research_service),
) -> LegalDocumentDownloadResponse:
    return await service.create_download_url(claims, document_id=document_id)


@router.post(
    "/documents",
    response_model=LegalDocumentDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_firm_legal_document(
    payload: CreateFirmLegalDocumentRequest,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: LegalResearchService = Depends(get_legal_research_service),
) -> LegalDocumentDetailResponse:
    return await service.add_firm_reference(claims, payload)


@router.post(
    "/documents/import",
    response_model=LegalDocumentDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Import a legal PDF (Act, Rule, or Judgment), extract text, chunk, and embed",
)
async def import_firm_legal_pdf(
    file: UploadFile = File(...),
    source_title: str = Form(..., min_length=2, max_length=200),
    title: str = Form(..., min_length=2, max_length=240),
    source_type: LegalSourceType = Form(default="case_law"),
    authority_level: LegalAuthorityLevel = Form(default="internal"),
    jurisdiction: str = Form(default="Pakistan", min_length=2, max_length=100),
    citation_string: str | None = Form(default=None, max_length=200),
    court_name: str | None = Form(default=None, max_length=200),
    decision_date: date | None = Form(default=None),
    source_url: str | None = Form(default=None, max_length=500),
    claims: VerifiedJwtClaims = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    service: LegalResearchService = Depends(get_legal_research_service),
) -> LegalDocumentDetailResponse:
    content = await file.read(settings.document_max_size_bytes + 1)
    return await service.import_firm_pdf(
        claims,
        source_title=source_title,
        title=title,
        filename=file.filename,
        content_bytes=content,
        source_type=source_type,
        authority_level=authority_level,
        jurisdiction=jurisdiction,
        citation_string=citation_string,
        court_name=court_name,
        decision_date=decision_date,
        source_url=source_url,
    )


@router.delete(
    "/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_firm_legal_document(
    document_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: LegalResearchService = Depends(get_legal_research_service),
) -> Response:
    await service.delete_firm_document(claims, document_id=document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/rag/query", response_model=LegalRagResponse)
async def query_legal_rag(
    payload: LegalRagQueryRequest,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: LegalResearchService = Depends(get_legal_research_service),
) -> LegalRagResponse:
    return await service.rag_query(claims, payload)


@router.get("/sessions", response_model=LegalResearchSessionListResponse)
async def list_research_sessions(
    case_id: UUID | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=50),
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: LegalResearchService = Depends(get_legal_research_service),
) -> LegalResearchSessionListResponse:
    return await service.list_sessions(claims, case_id=case_id, limit=limit)


@router.get("/sessions/{session_id}", response_model=LegalResearchSessionDetail)
async def get_research_session_detail(
    session_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: LegalResearchService = Depends(get_legal_research_service),
) -> LegalResearchSessionDetail:
    return await service.get_session_detail(claims, session_id=session_id)
