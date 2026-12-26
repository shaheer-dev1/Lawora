from __future__ import annotations

import base64
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pymupdf
import pytest
from pydantic import SecretStr

from app.config.settings import Settings
from app.core.exceptions import AppException
from app.core.security import _VERIFIED_SENTINEL, VerifiedJwtClaims
from app.main import create_app
from app.schemas.case_management import (
    CaseEventResponse,
    CasePartyResponse,
    CaseSummaryResponse,
    ClientResponse,
)
from app.schemas.documents import (
    DocumentAnalysisResponse,
    DocumentSummaryResponse,
    ExtractedEntityResponse,
)
from app.schemas.legal_research import LegalCitationItem, LegalResearchSessionDetail
from app.schemas.reports import GenerateReportRequest
from app.schemas.schedule import HearingResponse, TaskResponse
from app.services.pdf_report_generator import (
    CaseReportBundle,
    build_report_pdf,
    render_pdf_preview_pages,
)
from app.services.report_service import ReportService


def _settings() -> Settings:
    return Settings(
        app_env="test",
        supabase_url="https://example.supabase.co",
        supabase_anon_key=SecretStr("sb_publishable_test"),
    )


def _claims(user_id=None) -> VerifiedJwtClaims:
    return VerifiedJwtClaims(
        sub=user_id or uuid4(),
        email="advocate@example.com",
        email_verified=True,
        role="authenticated",
        issuer="https://example.supabase.co/auth/v1",
        audience="authenticated",
        expires_at=9999999999,
        _sentinel=_VERIFIED_SENTINEL,
    )


def test_build_report_pdf_escapes_xml_and_renders_png_preview() -> None:
    now = datetime.now(timezone.utc)
    firm_id = uuid4()
    case_id = uuid4()
    client_id = uuid4()
    doc_id = uuid4()
    uid = uuid4()

    bundle = CaseReportBundle(
        report_type="case_summary",
        title="Case Dossier — Khan & Sons v. State <2026>",
        firm_name="Chambers & Co.",
        generated_by_name="Adv. Bilal <Lead>",
        generated_at=now,
        case=CaseSummaryResponse(
            id=case_id,
            firm_id=firm_id,
            owner_user_id=uid,
            primary_client_id=client_id,
            primary_client_name="Khan & Sons",
            case_number="WP-2026-101 & 102",
            title="Khan & Sons v. Federation",
            description="Challenge involving Article 199 & recovery <urgent>.",
            case_type="constitutional",
            court_name="Islamabad High Court",
            court_location="Islamabad",
            jurisdiction="Pakistan",
            judge_name="Justice A. Malik",
            status="open",
            priority="high",
            visibility="firm",
            created_at=now,
            updated_at=now,
        ),
        primary_client=ClientResponse(
            id=client_id,
            firm_id=firm_id,
            owner_user_id=uid,
            client_type="organization",
            full_name="Khan & Sons Traders",
            phone="+92-300-1234567",
            email="khan@example.com",
            is_archived=False,
            created_at=now,
            updated_at=now,
        ),
        parties=[
            CasePartyResponse(
                id=uuid4(),
                firm_id=firm_id,
                case_id=case_id,
                party_role="petitioner",
                full_name="Tariq Khan",
                advocate_name="Adv. Bilal",
                created_at=now,
                updated_at=now,
            )
        ],
        events=[
            CaseEventResponse(
                id=uuid4(),
                firm_id=firm_id,
                case_id=case_id,
                created_by=uid,
                event_type="filing",
                title="Writ Petition Filed & Admitted",
                description="Notice issued to respondents.",
                event_at=now,
                visibility="firm",
                metadata={},
                created_at=now,
                updated_at=now,
            )
        ],
        hearings=[
            HearingResponse(
                id=uuid4(),
                firm_id=firm_id,
                case_id=case_id,
                created_by=uid,
                title="Arguments Hearing",
                hearing_type="arguments",
                court_name="Islamabad High Court",
                courtroom="Court 3",
                scheduled_at=now,
                status="scheduled",
                created_at=now,
                updated_at=now,
            )
        ],
        tasks=[
            TaskResponse(
                id=uuid4(),
                firm_id=firm_id,
                case_id=case_id,
                created_by=uid,
                title="Prepare Written Arguments",
                status="todo",
                priority="high",
                due_at=now,
                visibility="firm",
                is_overdue=True,
                created_at=now,
                updated_at=now,
            ),
            TaskResponse(
                id=uuid4(),
                firm_id=firm_id,
                case_id=case_id,
                created_by=uid,
                title="Collect Certified Copy",
                status="done",
                priority="medium",
                visibility="firm",
                completed_at=now,
                created_at=now,
                updated_at=now,
            ),
        ],
        documents=[
            DocumentSummaryResponse(
                id=doc_id,
                firm_id=firm_id,
                case_id=case_id,
                uploaded_by=uid,
                storage_bucket="case-documents",
                original_filename="impugned_order.pdf",
                mime_type="application/pdf",
                file_size_bytes=4200,
                page_count=2,
                document_category="order",
                processing_status="ready",
                ocr_used=False,
                visibility="firm",
                latest_analysis_status="completed",
                created_at=now,
                updated_at=now,
            )
        ],
        analyses_by_doc={
            str(doc_id): DocumentAnalysisResponse(
                id=uuid4(),
                firm_id=firm_id,
                case_id=case_id,
                document_id=doc_id,
                created_by=uid,
                analysis_type="summary",
                provider="gemini",
                model_name="gemini-3.5-flash-lite",
                prompt_version="doc_summary_v1",
                status="completed",
                summary="High Court issued stay order pending reply.",
                structured_output={
                    "extracted_facts": ["Stay granted on 2026-12-20"],
                    "obligations": [{"obligation": "Submit reply within 14 days"}],
                },
                created_at=now,
                updated_at=now,
            )
        },
        entities_by_doc={
            str(doc_id): [
                ExtractedEntityResponse(
                    id=uuid4(),
                    firm_id=firm_id,
                    case_id=case_id,
                    document_id=doc_id,
                    entity_type="court",
                    entity_value="Islamabad High Court",
                    created_at=now,
                )
            ]
        },
        research_sessions=[
            LegalResearchSessionDetail(
                id=uuid4(),
                title="Article 199 research",
                query_text="High Court writ jurisdiction",
                jurisdiction="Pakistan",
                status="completed",
                case_id=case_id,
                synthesized_answer="Article 199 applies when no adequate remedy exists.",
                result_count=1,
                citation_count=1,
                created_at=now,
                matches=[],
                citations=[
                    LegalCitationItem(
                        legal_document_id=uuid4(),
                        title="Constitution of Pakistan",
                        citation_text="Article 199",
                        section_ref="Article 199",
                        quoted_excerpt="Writ jurisdiction.",
                        verification_status="verified",
                    )
                ],
            )
        ],
    )

    pdf_bytes, sha, sections = build_report_pdf(bundle)
    assert pdf_bytes.startswith(b"%PDF")
    assert len(sha) == 64
    assert "Case Overview & Status" in sections
    assert "Uploaded Documents & AI Analysis" in sections
    assert "Legal Research & Citations" in sections

    pdf_doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    full_text = "\n".join(page.get_text() for page in pdf_doc)
    pdf_doc.close()
    assert "Khan & Sons Traders" in full_text
    assert "Arguments Hearing" in full_text
    assert "impugned_order.pdf" in full_text
    assert "High Court issued stay order" in full_text
    assert "Article 199" in full_text

    page_count, previews = render_pdf_preview_pages(pdf_bytes)
    assert page_count >= 1
    assert len(previews) == page_count
    png_bytes = base64.b64decode(previews[0].image_base64)
    assert png_bytes.startswith(b"\x89PNG")


class _FakeConn:
    def __init__(self, *, can_manage=True, has_role=True, firm_id=None):
        self.can_manage = can_manage
        self.has_role = has_role
        self.firm_id = firm_id

    async def fetchval(self, sql: str, *args):
        if "can_manage_case" in sql:
            return self.can_manage
        if "has_firm_role" in sql:
            return self.has_role
        if "FROM public.law_firms" in sql:
            return "Test Chambers"
        if "FROM public.profiles" in sql:
            return "Advocate Tester"
        return None


class _FakeDb:
    def __init__(self, conn):
        self._conn = conn

    @asynccontextmanager
    async def user_transaction(self, _claims):
        yield self._conn

    @asynccontextmanager
    async def system_transaction(self):
        yield self._conn


class _FakeStorage:
    def __init__(self):
        self.uploaded = []
        self.deleted = []

    async def upload_bytes(self, *, bucket, path, content, content_type):
        self.uploaded.append((bucket, path, len(content), content_type))

    async def delete_object(self, *, bucket, path):
        self.deleted.append((bucket, path))


@pytest.mark.asyncio
async def test_report_service_permissions_preview_and_storage_cleanup() -> None:
    now = datetime.now(timezone.utc)
    firm_id = uuid4()
    case_id = uuid4()
    uid = uuid4()

    case = CaseSummaryResponse(
        id=case_id,
        firm_id=firm_id,
        owner_user_id=uid,
        title="Sample Case",
        case_type="civil",
        status="open",
        priority="medium",
        visibility="firm",
        created_at=now,
        updated_at=now,
    )

    class _FakeCases:
        async def resolve_default_firm_id(self, *_a, **_kw):
            return firm_id

        async def get_case(self, *_a, **_kw):
            return case

        async def list_case_parties(self, *_a, **_kw):
            return []

        async def list_case_events(self, *_a, **_kw):
            return []

    class _FakeDocs:
        def __init__(self, can_manage=True):
            self._can = can_manage

        async def can_manage_case(self, *_a, **_kw):
            return self._can

        async def list_case_documents(self, *_a, **_kw):
            return []

    class _FakeSched:
        async def list_hearings(self, *_a, **_kw):
            return [], 0

        async def list_tasks(self, *_a, **_kw):
            return [], 0

    class _FakeClients:
        async def get_client(self, *_a, **_kw):
            return None

    class _FakeLegal:
        async def list_sessions(self, *_a, **_kw):
            return []

    class _FailingReportRepo:
        async def insert_report(self, *_a, **_kw):
            raise RuntimeError("Simulated DB error")

    storage = _FakeStorage()

    # 1. case_summary without case_id fails validation cleanly
    svc_ok = ReportService(
        db_manager=_FakeDb(_FakeConn()),  # type: ignore[arg-type]
        storage_client=storage,  # type: ignore[arg-type]
        report_repository=_FailingReportRepo(),  # type: ignore[arg-type]
        case_repository=_FakeCases(),  # type: ignore[arg-type]
        client_repository=_FakeClients(),  # type: ignore[arg-type]
        schedule_repository=_FakeSched(),  # type: ignore[arg-type]
        document_repository=_FakeDocs(True),  # type: ignore[arg-type]
        legal_research_repository=_FakeLegal(),  # type: ignore[arg-type]
    )
    with pytest.raises(AppException) as err1:
        await svc_ok.preview_report(
            _claims(uid), GenerateReportRequest(report_type="case_summary", case_id=None)
        )
    assert err1.value.status_code == 400

    # 2. Viewer / unpermitted member blocked with 403
    svc_ro = ReportService(
        db_manager=_FakeDb(_FakeConn()),  # type: ignore[arg-type]
        storage_client=storage,  # type: ignore[arg-type]
        case_repository=_FakeCases(),  # type: ignore[arg-type]
        document_repository=_FakeDocs(False),  # type: ignore[arg-type]
    )
    with pytest.raises(AppException) as err2:
        await svc_ro.generate_report(
            _claims(uid), GenerateReportRequest(case_id=case_id, report_type="case_summary")
        )
    assert err2.value.status_code == 403

    # 3. Preview works WITHOUT touching Supabase Storage
    prev = await svc_ok.preview_report(
        _claims(uid), GenerateReportRequest(case_id=case_id, report_type="case_summary")
    )
    assert prev.page_count >= 1
    assert len(prev.preview_pages) >= 1
    assert storage.uploaded == []

    # 4. Failed DB insert triggers orphan Storage deletion cleanup
    with pytest.raises(RuntimeError):
        await svc_ok.generate_report(
            _claims(uid), GenerateReportRequest(case_id=case_id, report_type="case_summary")
        )
    assert len(storage.uploaded) == 1
    assert len(storage.deleted) == 1
    assert storage.uploaded[0][1] == storage.deleted[0][1]
    assert storage.uploaded[0][1].startswith(f"{firm_id}/{case_id}/".lower())


def test_report_routes_require_jwt() -> None:
    import asyncio

    app = create_app(settings=_settings())
    rid = uuid4()
    cid = uuid4()
    transport = httpx.ASGITransport(app=app)

    async def _run():
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            r1 = await c.post("/api/v1/reports/preview", json={"case_id": str(cid)})
            r2 = await c.post("/api/v1/reports", json={"case_id": str(cid)})
            r3 = await c.get("/api/v1/reports")
            r4 = await c.get(f"/api/v1/cases/{cid}/reports")
            r5 = await c.get(f"/api/v1/reports/{rid}/preview")
            r6 = await c.get(f"/api/v1/reports/{rid}/download")
            r7 = await c.delete(f"/api/v1/reports/{rid}")
            return [r.status_code for r in (r1, r2, r3, r4, r5, r6, r7)]

    assert asyncio.run(_run()) == [401, 401, 401, 401, 401, 401, 401]
