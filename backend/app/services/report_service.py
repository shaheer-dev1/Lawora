from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timezone
from uuid import UUID, uuid4

import asyncpg
from fastapi import status

from app.core.exceptions import AppException
from app.core.security import VerifiedJwtClaims
from app.database.connection import DatabaseManager
from app.repositories.case_repository import CaseRepository
from app.repositories.client_repository import ClientRepository
from app.repositories.document_repository import DocumentRepository
from app.repositories.legal_research_repository import LegalResearchRepository
from app.repositories.report_repository import ReportRepository
from app.repositories.schedule_repository import ScheduleRepository
from app.schemas.documents import DocumentAnalysisResponse, ExtractedEntityResponse
from app.schemas.legal_research import LegalResearchSessionDetail
from app.schemas.reports import (
    GeneratedReportListResponse,
    GeneratedReportResponse,
    GenerateReportRequest,
    ReportDownloadResponse,
    ReportPreviewResponse,
    ReportSummaryMetrics,
)
from app.services.pdf_report_generator import (
    CaseReportBundle,
    build_report_pdf,
    render_pdf_preview_pages,
)
from app.services.storage_service import (
    GENERATED_REPORTS_BUCKET,
    SupabaseStorageClient,
)

logger = logging.getLogger("casediary.reports")

_SIGNED_DOWNLOAD_TTL_SECONDS = 120
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._\- ]+")


def _safe_pdf_filename(title: str) -> str:
    cleaned = _SAFE_NAME_RE.sub("_", title.strip()).strip(" ._") or "lawora_report"
    if not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned[:120]}.pdf"
    return cleaned


def _default_report_title(report_type: str, case_title: str | None) -> str:
    label = report_type.replace("_", " ").title()
    if case_title:
        return f"{label} — {case_title}"[:200]
    return f"{label} — Workspace Report"


class ReportService:
    """Service orchestrating Phase 8 PDF report assembly, preview, Storage upload, and RLS access."""

    def __init__(
        self,
        *,
        db_manager: DatabaseManager,
        storage_client: SupabaseStorageClient,
        report_repository: ReportRepository | None = None,
        case_repository: CaseRepository | None = None,
        client_repository: ClientRepository | None = None,
        schedule_repository: ScheduleRepository | None = None,
        document_repository: DocumentRepository | None = None,
        legal_research_repository: LegalResearchRepository | None = None,
    ) -> None:
        self._db = db_manager
        self._storage = storage_client
        self._reports = report_repository or ReportRepository()
        self._cases = case_repository or CaseRepository()
        self._clients = client_repository or ClientRepository()
        self._schedule = schedule_repository or ScheduleRepository()
        self._docs = document_repository or DocumentRepository()
        self._legal = legal_research_repository or LegalResearchRepository()

    async def _assemble_bundle(
        self, claims: VerifiedJwtClaims, payload: GenerateReportRequest
    ) -> tuple[UUID, CaseReportBundle]:
        async with self._db.user_transaction(claims) as conn:
            if payload.case_id is not None:
                case = await self._cases.get_case(conn, case_id=payload.case_id)
                if case is None:
                    raise AppException(
                        "Case not found in your workspace.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="case_not_found",
                    )
                firm_id = case.firm_id
                can_manage = await self._docs.can_manage_case(
                    conn, firm_id=firm_id, case_id=case.id
                )
                if not can_manage:
                    raise AppException(
                        "You do not have permission to generate reports for this case.",
                        status_code=status.HTTP_403_FORBIDDEN,
                        code="forbidden",
                    )
                if payload.report_type == "firm_activity":
                    is_admin = await conn.fetchval(
                        "SELECT private.has_firm_role($1, ARRAY['owner', 'admin'])",
                        firm_id,
                    )
                    if not is_admin:
                        raise AppException(
                            "Only firm owners or admins can generate firm activity reports.",
                            status_code=status.HTTP_403_FORBIDDEN,
                            code="forbidden",
                        )

                primary_client = (
                    await self._clients.get_client(
                        conn, client_id=case.primary_client_id
                    )
                    if case.primary_client_id is not None
                    else None
                )
                parties = await self._cases.list_case_parties(conn, case_id=case.id)
                events = await self._cases.list_case_events(conn, case_id=case.id)
                hearings, _ = await self._schedule.list_hearings(
                    conn, case_id=case.id, scope="all", limit=100
                )
                tasks, _ = await self._schedule.list_tasks(
                    conn, case_id=case.id, limit=100
                )

                documents = (
                    await self._docs.list_case_documents(conn, case_id=case.id)
                    if payload.include_documents
                    else []
                )
                analyses_by_doc: dict[str, DocumentAnalysisResponse] = {}
                entities_by_doc: dict[str, list[ExtractedEntityResponse]] = {}
                if payload.include_documents and payload.include_ai_analysis:
                    for doc in documents:
                        an = await self._docs.get_latest_completed_analysis(
                            conn, document_id=doc.id, analysis_type="summary"
                        )
                        if an is not None:
                            analyses_by_doc[str(doc.id)] = an
                            ents = await self._docs.list_extracted_entities(
                                conn, document_id=doc.id, analysis_id=an.id
                            )
                            entities_by_doc[str(doc.id)] = ents

                research_sessions: list[LegalResearchSessionDetail] = []
                if payload.include_research:
                    summaries = await self._legal.list_sessions(
                        conn, case_id=case.id, limit=10
                    )
                    for s in summaries:
                        detail = await self._legal.get_session_detail(
                            conn, session_id=s.id
                        )
                        if detail is not None:
                            research_sessions.append(detail)

                firm_cases = []
            else:
                if payload.report_type == "case_summary":
                    raise AppException(
                        "Please select a case for a Case Summary report.",
                        status_code=status.HTTP_400_BAD_REQUEST,
                        code="case_required",
                    )
                firm_id = await self._cases.resolve_default_firm_id(
                    conn, user_id=claims.sub
                )
                if firm_id is None:
                    raise AppException(
                        "No active workspace found.",
                        status_code=status.HTTP_409_CONFLICT,
                        code="workspace_not_initialized",
                    )
                if payload.report_type == "firm_activity":
                    is_admin = await conn.fetchval(
                        "SELECT private.has_firm_role($1, ARRAY['owner', 'admin'])",
                        firm_id,
                    )
                    if not is_admin:
                        raise AppException(
                            "Only firm owners or admins can generate firm activity reports.",
                            status_code=status.HTTP_403_FORBIDDEN,
                            code="forbidden",
                        )
                else:
                    can_write = await conn.fetchval(
                        "SELECT private.has_firm_role($1, ARRAY['owner', 'admin', 'lawyer', 'paralegal'])",
                        firm_id,
                    )
                    if not can_write:
                        raise AppException(
                            "You do not have permission to generate workspace reports.",
                            status_code=status.HTTP_403_FORBIDDEN,
                            code="forbidden",
                        )

                case = None
                primary_client = None
                parties = []
                events = []
                firm_cases, _ = await self._cases.list_cases(
                    conn,
                    firm_id=firm_id,
                    search=None,
                    status=None,
                    priority=None,
                    limit=50,
                    offset=0,
                )
                hearings, _ = await self._schedule.list_hearings(
                    conn, scope="all", limit=100
                )
                tasks, _ = await self._schedule.list_tasks(conn, limit=100)
                documents = []
                analyses_by_doc = {}
                entities_by_doc = {}
                research_sessions = []
                if payload.include_research:
                    summaries = await self._legal.list_sessions(conn, limit=10)
                    for s in summaries:
                        detail = await self._legal.get_session_detail(
                            conn, session_id=s.id
                        )
                        if detail is not None:
                            research_sessions.append(detail)

            firm_name = (
                await conn.fetchval(
                    "SELECT name FROM public.law_firms WHERE id = $1", firm_id
                )
                or "Workspace"
            )
            profile_name = (
                await conn.fetchval(
                    "SELECT full_name FROM public.profiles WHERE id = $1", claims.sub
                )
                or claims.email
                or "Counsel"
            )

        title = payload.title or _default_report_title(
            payload.report_type, case.title if case else None
        )
        bundle = CaseReportBundle(
            report_type=payload.report_type,
            title=title,
            firm_name=firm_name,
            generated_by_name=profile_name,
            generated_at=datetime.now(timezone.utc),
            case=case,
            primary_client=primary_client,
            parties=parties,
            events=events,
            hearings=hearings,
            tasks=tasks,
            documents=documents,
            analyses_by_doc=analyses_by_doc,
            entities_by_doc=entities_by_doc,
            research_sessions=research_sessions,
            firm_cases=firm_cases,
            custom_notes=payload.custom_notes,
            include_ai_analysis=payload.include_ai_analysis,
            include_documents=payload.include_documents,
            include_research=payload.include_research,
        )
        return firm_id, bundle

    async def preview_report(
        self, claims: VerifiedJwtClaims, payload: GenerateReportRequest
    ) -> ReportPreviewResponse:
        """Assemble live DB records, render the exact ReportLab PDF, and emit page previews without saving."""
        _firm_id, bundle = await self._assemble_bundle(claims, payload)
        pdf_bytes, _checksum, sections = await asyncio.to_thread(
            build_report_pdf, bundle
        )
        page_count, preview_pages = await asyncio.to_thread(
            render_pdf_preview_pages, pdf_bytes
        )
        return ReportPreviewResponse(
            title=bundle.title,
            report_type=payload.report_type,
            case_id=bundle.case.id if bundle.case else None,
            case_title=bundle.case.title if bundle.case else None,
            filename=_safe_pdf_filename(bundle.title),
            page_count=page_count,
            file_size_bytes=len(pdf_bytes),
            summary_metrics=bundle.metrics(),
            sections_included=sections,
            preview_pages=preview_pages,
        )

    async def generate_report(
        self, claims: VerifiedJwtClaims, payload: GenerateReportRequest
    ) -> GeneratedReportResponse:
        """Generate PDF report, upload to private `generated-reports` Storage, and record metadata."""
        firm_id, bundle = await self._assemble_bundle(claims, payload)
        pdf_bytes, checksum, _sections = await asyncio.to_thread(
            build_report_pdf, bundle
        )

        report_id = uuid4()
        case_segment = str(bundle.case.id).lower() if bundle.case else "firm"
        storage_path = f"{firm_id}/{case_segment}/{report_id}.pdf".lower()

        await self._storage.upload_bytes(
            bucket=GENERATED_REPORTS_BUCKET,
            path=storage_path,
            content=pdf_bytes,
            content_type="application/pdf",
        )

        try:
            async with self._db.system_transaction() as conn:
                await self._reports.insert_report(
                    conn,
                    report_id=report_id,
                    firm_id=firm_id,
                    case_id=bundle.case.id if bundle.case else None,
                    generated_by=claims.sub,
                    report_type=payload.report_type,
                    title=bundle.title,
                    storage_bucket=GENERATED_REPORTS_BUCKET,
                    storage_path=storage_path,
                    file_size_bytes=len(pdf_bytes),
                    sha256_checksum=checksum,
                    visibility=payload.visibility,
                )
        except Exception as exc:
            logger.warning(
                "report_db_insert_failed_cleaning_storage",
                extra={"error_type": type(exc).__name__},
            )
            try:
                await self._storage.delete_object(
                    bucket=GENERATED_REPORTS_BUCKET, path=storage_path
                )
            except Exception:
                logger.warning("report_orphan_storage_cleanup_failed")
            if isinstance(exc, asyncpg.PostgresError):
                raise AppException(
                    "Could not save generated report metadata.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="report_save_failed",
                ) from exc
            raise

        async with self._db.user_transaction(claims) as conn:
            created = await self._reports.get_report(conn, report_id=report_id)
            assert created is not None
            return created

    async def list_reports(
        self,
        claims: VerifiedJwtClaims,
        *,
        case_id: UUID | None = None,
        report_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> GeneratedReportListResponse:
        async with self._db.user_transaction(claims) as conn:
            items, total = await self._reports.list_reports(
                conn,
                case_id=case_id,
                report_type=report_type,
                limit=limit,
                offset=offset,
            )
            return GeneratedReportListResponse(items=items, total=total)

    async def get_report(
        self, claims: VerifiedJwtClaims, *, report_id: UUID
    ) -> GeneratedReportResponse:
        async with self._db.user_transaction(claims) as conn:
            report = await self._reports.get_report(conn, report_id=report_id)
            if report is None:
                raise AppException(
                    "Report not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="report_not_found",
                )
            return report

    async def preview_saved_report(
        self, claims: VerifiedJwtClaims, *, report_id: UUID
    ) -> ReportPreviewResponse:
        async with self._db.user_transaction(claims) as conn:
            info = await self._reports.get_report_storage_info(
                conn, report_id=report_id
            )
        if info is None:
            raise AppException(
                "Report not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="report_not_found",
            )

        pdf_bytes = await self._storage.download_bytes(
            bucket=info["storage_bucket"],
            path=info["storage_path"],
        )
        page_count, preview_pages = await asyncio.to_thread(
            render_pdf_preview_pages, pdf_bytes
        )
        return ReportPreviewResponse(
            title=info["title"],
            report_type=info["report_type"],
            case_id=info["case_id"],
            case_title=info["case_title"],
            filename=_safe_pdf_filename(info["title"]),
            page_count=page_count,
            file_size_bytes=len(pdf_bytes),
            summary_metrics=ReportSummaryMetrics(),
            sections_included=[],
            preview_pages=preview_pages,
        )

    async def create_download_url(
        self, claims: VerifiedJwtClaims, *, report_id: UUID
    ) -> ReportDownloadResponse:
        async with self._db.user_transaction(claims) as conn:
            info = await self._reports.get_report_storage_info(
                conn, report_id=report_id
            )
        if info is None:
            raise AppException(
                "Report not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="report_not_found",
            )

        filename = _safe_pdf_filename(info["title"])
        signed_url = await self._storage.create_signed_download_url(
            bucket=info["storage_bucket"],
            path=info["storage_path"],
            expires_in_seconds=_SIGNED_DOWNLOAD_TTL_SECONDS,
            download_filename=filename,
        )
        return ReportDownloadResponse(
            signed_url=signed_url,
            expires_in_seconds=_SIGNED_DOWNLOAD_TTL_SECONDS,
            filename=filename,
            mime_type=info["mime_type"],
        )

    async def delete_report(
        self, claims: VerifiedJwtClaims, *, report_id: UUID
    ) -> None:
        async with self._db.user_transaction(claims) as conn:
            deleted = await self._reports.delete_report_returning_storage(
                conn, report_id=report_id
            )
            if deleted is None:
                raise AppException(
                    "Report not found or you do not have permission to delete it.",
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="report_not_found",
                )
            await self._storage.delete_object(
                bucket=deleted["storage_bucket"],
                path=deleted["storage_path"],
            )
