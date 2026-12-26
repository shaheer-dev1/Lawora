from __future__ import annotations

import asyncio
import logging
import re
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg
from fastapi import status

from app.config.settings import Settings
from app.core.exceptions import AppException
from app.core.security import VerifiedJwtClaims
from app.database.connection import DatabaseManager
from app.repositories.case_repository import CaseRepository
from app.repositories.document_repository import DocumentRepository
from app.schemas.documents import (
    AnalysisType,
    DocumentAnalysisResponse,
    DocumentCategory,
    DocumentDetailResponse,
    DocumentDownloadResponse,
    DocumentListResponse,
    DocumentSummaryResponse,
    DocumentVisibility,
)
from app.services.gemini_service import PROMPT_VERSION, GeminiDocumentAnalyzer
from app.services.storage_service import CASE_DOCUMENTS_BUCKET, SupabaseStorageClient
from app.utils.pdf_extractor import DocumentExtractionError, extract_pdf_text

logger = logging.getLogger("casediary.documents")

_SIGNED_DOWNLOAD_TTL_SECONDS = 120
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._\- ]+")


def _sanitize_filename(raw_name: str | None) -> str:
    base = Path(raw_name or "document.pdf").name.strip()
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip(" ._")
    if not cleaned:
        cleaned = "document.pdf"
    if not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned}.pdf"
    return cleaned[:200]


class DocumentService:
    """Application service for Phase 4 document upload, storage, extraction, and Gemini analysis.

    Authorization invariant:
    - Every user-facing operation verifies access inside `DatabaseManager.user_transaction(claims)`
      first so PostgreSQL RLS enforces tenant isolation, roles, and private visibility.
    - `system_transaction()` is used only after authorization succeeds for backend-only writes
      (`case_documents` inserts, `document_chunks`, `document_analyses`, `extracted_entities`).
    """

    def __init__(
        self,
        *,
        settings: Settings,
        db_manager: DatabaseManager,
        storage_client: SupabaseStorageClient,
        gemini_analyzer: GeminiDocumentAnalyzer,
        document_repository: DocumentRepository | None = None,
        case_repository: CaseRepository | None = None,
    ) -> None:
        self._settings = settings
        self._db_manager = db_manager
        self._storage = storage_client
        self._gemini = gemini_analyzer
        self._docs = document_repository or DocumentRepository()
        self._cases = case_repository or CaseRepository()

    async def list_case_documents(
        self, claims: VerifiedJwtClaims, *, case_id: UUID
    ) -> DocumentListResponse:
        async with self._db_manager.user_transaction(claims) as conn:
            case = await self._cases.get_case(conn, case_id=case_id)
            if case is None:
                raise AppException(
                    "Case not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="case_not_found",
                )
            items = await self._docs.list_case_documents(conn, case_id=case_id)
            return DocumentListResponse(items=items, total=len(items))

    async def get_document_detail(
        self, claims: VerifiedJwtClaims, *, document_id: UUID
    ) -> DocumentDetailResponse:
        async with self._db_manager.user_transaction(claims) as conn:
            doc = await self._docs.get_document(conn, document_id=document_id)
            if doc is None:
                raise AppException(
                    "Document not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="document_not_found",
                )
            chunk_count = await self._docs.count_chunks(conn, document_id=document_id)
            analyses = await self._docs.list_document_analyses(
                conn, document_id=document_id
            )
            latest_analysis = analyses[0] if analyses else None
            entities = await self._docs.list_extracted_entities(
                conn,
                document_id=document_id,
                analysis_id=(
                    latest_analysis.id
                    if latest_analysis and latest_analysis.status == "completed"
                    else None
                ),
            )
            return DocumentDetailResponse(
                **doc.model_dump(),
                chunk_count=chunk_count,
                latest_analysis=latest_analysis,
                analyses=analyses,
                entities=entities,
            )

    async def upload_document(
        self,
        claims: VerifiedJwtClaims,
        *,
        case_id: UUID,
        filename: str | None,
        content_bytes: bytes,
        document_category: DocumentCategory = "other",
        visibility: DocumentVisibility = "firm",
    ) -> DocumentSummaryResponse:
        # 1. Authorize target case and role under RLS before touching files or Storage.
        async with self._db_manager.user_transaction(claims) as conn:
            case = await self._cases.get_case(conn, case_id=case_id)
            if case is None:
                raise AppException(
                    "Case not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="case_not_found",
                )
            can_manage = await self._docs.can_manage_case(
                conn, firm_id=case.firm_id, case_id=case.id
            )
            if not can_manage:
                raise AppException(
                    "You do not have permission to upload documents to this case.",
                    status_code=status.HTTP_403_FORBIDDEN,
                    code="forbidden",
                )
            firm_id = case.firm_id

        # 2. Validate PDF bytes & extract text off the event loop.
        safe_filename = _sanitize_filename(filename)
        try:
            extraction = await asyncio.to_thread(
                extract_pdf_text,
                content_bytes,
                max_size_bytes=self._settings.document_max_size_bytes,
            )
        except DocumentExtractionError as exc:
            raise AppException(
                exc.message,
                status_code=(
                    status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
                    if exc.code == "file_too_large"
                    else status.HTTP_400_BAD_REQUEST
                ),
                code=exc.code,
            ) from exc

        # 3. Upload to private Supabase Storage bucket with schema-valid lowercase UUID path.
        document_id = uuid4()
        blob_id = uuid4()
        storage_path = f"{firm_id}/{case_id}/{document_id}/{blob_id}.pdf".lower()

        await self._storage.upload_bytes(
            bucket=CASE_DOCUMENTS_BUCKET,
            path=storage_path,
            content=content_bytes,
            content_type="application/pdf",
        )

        # Determine honest processing status based on actual extracted text.
        if extraction.full_text:
            processing_status = "ready"
            processing_error = None
        else:
            processing_status = "failed"
            processing_error = (
                extraction.ocr_warning
                or "No readable text could be extracted from this PDF."
            )

        # 4. Persist metadata + extracted text chunks atomically; clean up Storage on failure.
        try:
            async with self._db_manager.system_transaction() as conn:
                created = await self._docs.insert_document(
                    conn,
                    document_id=document_id,
                    firm_id=firm_id,
                    case_id=case_id,
                    uploaded_by=claims.sub,
                    storage_bucket=CASE_DOCUMENTS_BUCKET,
                    storage_path=storage_path,
                    original_filename=safe_filename,
                    mime_type="application/pdf",
                    file_size_bytes=len(content_bytes),
                    sha256_checksum=extraction.sha256_checksum,
                    page_count=extraction.page_count,
                    document_category=document_category,
                    processing_status=processing_status,
                    processing_error=processing_error,
                    ocr_used=extraction.ocr_used,
                    extracted_text_preview=extraction.preview or None,
                    visibility=visibility,
                )
                await self._docs.insert_chunks(
                    conn,
                    firm_id=firm_id,
                    case_id=case_id,
                    document_id=document_id,
                    chunks=extraction.chunks,
                )
                await self._cases.create_case_event(
                    conn,
                    firm_id=firm_id,
                    case_id=case_id,
                    created_by=claims.sub,
                    event_type="document",
                    title=f"Document uploaded: {safe_filename}"[:200],
                    description=(
                        f"Category: {document_category.replace('_', ' ')}. "
                        f"Status: {processing_status}."
                    ),
                    visibility=visibility,
                    metadata={
                        "document_id": str(document_id),
                        "filename": safe_filename,
                        "category": document_category,
                        "processing_status": processing_status,
                        "ocr_used": extraction.ocr_used,
                    },
                )
                return created
        except Exception as exc:
            logger.warning(
                "document_db_insert_failed_cleaning_storage",
                extra={"error_type": type(exc).__name__},
            )
            try:
                await self._storage.delete_object(
                    bucket=CASE_DOCUMENTS_BUCKET, path=storage_path
                )
            except Exception:
                logger.warning("orphan_storage_cleanup_failed")
            if isinstance(exc, asyncpg.PostgresError):
                raise AppException(
                    "Could not save document metadata.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="document_save_failed",
                ) from exc
            raise

    async def create_download_url(
        self, claims: VerifiedJwtClaims, *, document_id: UUID
    ) -> DocumentDownloadResponse:
        async with self._db_manager.user_transaction(claims) as conn:
            info = await self._docs.get_document_storage_info(
                conn, document_id=document_id
            )
            if info is None:
                raise AppException(
                    "Document not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="document_not_found",
                )

        signed_url = await self._storage.create_signed_download_url(
            bucket=info["storage_bucket"],
            path=info["storage_path"],
            expires_in_seconds=_SIGNED_DOWNLOAD_TTL_SECONDS,
            download_filename=info["original_filename"],
        )
        return DocumentDownloadResponse(
            signed_url=signed_url,
            expires_in_seconds=_SIGNED_DOWNLOAD_TTL_SECONDS,
            filename=info["original_filename"],
            mime_type=info["mime_type"],
        )

    async def delete_document(
        self, claims: VerifiedJwtClaims, *, document_id: UUID
    ) -> None:
        async with self._db_manager.user_transaction(claims) as conn:
            deleted = await self._docs.delete_document_returning_storage(
                conn, document_id=document_id
            )
            if deleted is None:
                raise AppException(
                    "Document not found or not permitted to delete.",
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="document_not_found",
                )
            # Delete Storage blob before committing DB tx so a Storage failure rolls back DB safely.
            await self._storage.delete_object(
                bucket=deleted["storage_bucket"],
                path=deleted["storage_path"],
            )

    async def analyze_document(
        self,
        claims: VerifiedJwtClaims,
        *,
        document_id: UUID,
        analysis_type: AnalysisType = "summary",
        force: bool = False,
    ) -> DocumentAnalysisResponse:
        # 1. Authorize access + check cached analysis inside user_transaction(claims).
        async with self._db_manager.user_transaction(claims) as conn:
            doc = await self._docs.get_document(conn, document_id=document_id)
            if doc is None:
                raise AppException(
                    "Document not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="document_not_found",
                )
            if not force:
                cached = await self._docs.get_latest_completed_analysis(
                    conn, document_id=document_id, analysis_type=analysis_type
                )
                if cached is not None:
                    return cached

            can_manage = await self._docs.can_manage_case(
                conn, firm_id=doc.firm_id, case_id=doc.case_id
            )
            if not can_manage:
                raise AppException(
                    "You do not have permission to run AI analysis on this document.",
                    status_code=status.HTTP_403_FORBIDDEN,
                    code="forbidden",
                )
            extracted_text = await self._docs.get_document_text(
                conn, document_id=document_id
            )

        if not extracted_text:
            raise AppException(
                doc.processing_error
                or "No extractable text is available for this document to analyze.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="no_extractable_text",
            )

        # Fail fast before writing status changes if Gemini is not configured.
        if not self._gemini.is_configured:
            raise AppException(
                "Gemini API is not configured on the backend. Set GEMINI_API_KEY in backend/.env.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="ai_not_configured",
            )

        # 2. Mark document as analyzing.
        async with self._db_manager.system_transaction() as conn:
            await self._docs.update_processing_status(
                conn,
                document_id=document_id,
                processing_status="analyzing",
                processing_error=None,
            )

        # 3. Call Gemini (single economical request).
        try:
            output = await self._gemini.analyze_document_text(
                document_name=doc.original_filename,
                text=extracted_text,
            )
        except AppException as exc:
            async with self._db_manager.system_transaction() as conn:
                await self._docs.insert_analysis(
                    conn,
                    firm_id=doc.firm_id,
                    case_id=doc.case_id,
                    document_id=document_id,
                    created_by=claims.sub,
                    analysis_type=analysis_type,
                    provider=self._settings.ai_provider,
                    model_name=self._settings.gemini_model,
                    prompt_version=PROMPT_VERSION,
                    status="failed",
                    error_message=exc.message,
                )
                await self._docs.update_processing_status(
                    conn,
                    document_id=document_id,
                    processing_status="ready",
                    processing_error=None,
                )
            raise

        # 4. Save completed analysis + extracted entities atomically.
        async with self._db_manager.system_transaction() as conn:
            saved = await self._docs.insert_analysis(
                conn,
                firm_id=doc.firm_id,
                case_id=doc.case_id,
                document_id=document_id,
                created_by=claims.sub,
                analysis_type=analysis_type,
                provider=output.provider,
                model_name=output.model_name,
                prompt_version=output.prompt_version,
                status="completed",
                summary=output.summary,
                structured_output=output.structured_output,
                input_tokens=output.input_tokens,
                output_tokens=output.output_tokens,
            )
            await self._docs.replace_analysis_entities(
                conn,
                firm_id=doc.firm_id,
                case_id=doc.case_id,
                document_id=document_id,
                analysis_id=saved.id,
                entities=output.entities,
            )
            await self._docs.update_processing_status(
                conn,
                document_id=document_id,
                processing_status="ready",
                processing_error=None,
            )
            return saved
