from __future__ import annotations

import asyncio
import json
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import fitz
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from jwt.algorithms import ECAlgorithm
from pydantic import SecretStr

from app.config.settings import Settings
from app.core.exceptions import AppException
from app.core.security import SupabaseJwtVerifier
from app.main import create_app
from app.schemas.documents import DocumentAnalysisResponse, DocumentSummaryResponse
from app.services.document_service import DocumentService, _sanitize_filename
from app.services.gemini_service import GeminiDocumentAnalyzer
from app.utils.pdf_extractor import (
    DocumentExtractionError,
    extract_pdf_text,
)


def _make_pdf_bytes(text: str | None = None) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    if text:
        page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _test_settings(**overrides) -> Settings:
    values = {
        "app_env": "test",
        "database_url": None,
        "supabase_url": "https://example.supabase.co",
        "supabase_anon_key": SecretStr("sb_publishable_test"),
        "supabase_service_role_key": SecretStr("sb_secret_test"),
        "gemini_api_key": None,
        "gemini_model": "gemini-2.5-flash",
        "gemini_timeout_seconds": 5.0,
    }
    values.update(overrides)
    return Settings(**values)


# ---------------------------------------------------------------------------
# PDF validation & extraction
# ---------------------------------------------------------------------------


def test_extract_text_pdf_produces_chunks_and_checksum() -> None:
    pdf_bytes = _make_pdf_bytes(
        "Islamabad High Court. Writ Petition No. 412/2026. "
        "Petitioner Tariq Khan seeks injunctive relief by 30 January 2027."
    )
    result = extract_pdf_text(pdf_bytes, max_size_bytes=1024 * 1024)
    assert result.page_count == 1
    assert "Writ Petition No. 412/2026" in result.full_text
    assert result.ocr_used is False
    assert result.ocr_warning is None
    assert len(result.sha256_checksum) == 64
    assert len(result.chunks) == 1
    assert result.chunks[0].page_start == 1
    assert result.chunks[0].page_end == 1


def test_extract_blank_pdf_degrades_gracefully(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.utils.pdf_extractor._find_tesseract_cmd", lambda: None)
    pdf_bytes = _make_pdf_bytes(None)
    result = extract_pdf_text(pdf_bytes, max_size_bytes=1024 * 1024)
    assert result.page_count == 1
    assert result.full_text == ""
    assert result.ocr_used is False
    assert result.ocr_warning is not None
    assert "Tesseract OCR" in result.ocr_warning
    assert result.chunks == []


@pytest.mark.parametrize(
    ("payload", "max_bytes", "expected_code"),
    [
        (b"", 1024, "empty_file"),
        (b"%PDF-1.7" + b"0" * 200, 100, "file_too_large"),
        (b"not a pdf at all", 1024, "unsupported_file_type"),
        (b"%PDF-1.7 corrupted garbage", 1024, "corrupted_pdf"),
    ],
)
def test_extract_invalid_pdf_raises_typed_error(
    payload: bytes, max_bytes: int, expected_code: str
) -> None:
    with pytest.raises(DocumentExtractionError) as exc_info:
        extract_pdf_text(payload, max_size_bytes=max_bytes)
    assert exc_info.value.code == expected_code


def test_sanitize_filename_strips_paths_and_enforces_pdf_ext() -> None:
    assert _sanitize_filename("../../evil/petition<1>") == "petition_1.pdf"
    assert _sanitize_filename("contract.PDF") == "contract.PDF"
    assert _sanitize_filename("") == "document.pdf"


# ---------------------------------------------------------------------------
# Gemini analyzer parsing & error handling
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_gemini_unconfigured_returns_503() -> None:
    analyzer = GeminiDocumentAnalyzer(_test_settings(gemini_api_key=None))
    assert analyzer.is_configured is False
    with pytest.raises(AppException) as exc_info:
        await analyzer.analyze_document_text(document_name="a.pdf", text="Some text")
    assert exc_info.value.status_code == 503
    assert exc_info.value.code == "ai_not_configured"


@pytest.mark.asyncio
async def test_gemini_parses_structured_output_and_filters_invalid_entity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    analyzer = GeminiDocumentAnalyzer(
        _test_settings(gemini_api_key=SecretStr("fake-key"))
    )
    fake_payload = {
        "summary": "Writ petition challenging a municipal notice.",
        "extracted_facts": ["Filed in Islamabad High Court."],
        "obligations": [
            {
                "party": "Respondent",
                "obligation": "Submit reply within 14 days",
                "due_or_date": "2027-01-30",
                "source_excerpt": "shall file reply within 14 days",
            }
        ],
        "ai_interpretation": {
            "overview": "Timeline compliance is the primary immediate risk.",
            "key_issues": ["Notice validity"],
            "risks_or_gaps": ["Missing annexure date"],
        },
        "entities": [
            {"entity_type": "court", "entity_value": "Islamabad High Court"},
            {"entity_type": "bogus_type", "entity_value": "Should be ignored"},
        ],
    }
    fake_resp = SimpleNamespace(
        text=json.dumps(fake_payload),
        usage_metadata=SimpleNamespace(prompt_token_count=120, candidates_token_count=85),
    )
    monkeypatch.setattr(analyzer, "_call_gemini_sync", lambda _prompt: fake_resp)

    output = await analyzer.analyze_document_text(
        document_name="petition.pdf",
        text="Islamabad High Court petition text.",
    )
    assert output.provider == "gemini"
    assert output.summary == "Writ petition challenging a municipal notice."
    assert output.structured_output["extracted_facts"] == ["Filed in Islamabad High Court."]
    assert len(output.structured_output["obligations"]) == 1
    assert "disclaimer" in output.structured_output["ai_interpretation"]
    assert len(output.entities) == 1
    assert output.entities[0]["entity_type"] == "court"
    assert output.input_tokens == 120
    assert output.output_tokens == 85


@pytest.mark.asyncio
async def test_gemini_maps_quota_timeout_and_invalid_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    analyzer = GeminiDocumentAnalyzer(
        _test_settings(gemini_api_key=SecretStr("fake-key"), gemini_timeout_seconds=0.05)
    )

    def _quota(_prompt: str):
        raise RuntimeError("429 RESOURCE_EXHAUSTED quota exceeded")

    monkeypatch.setattr(analyzer, "_call_gemini_sync", _quota)
    with pytest.raises(AppException) as quota_exc:
        await analyzer.analyze_document_text(document_name="a.pdf", text="text")
    assert quota_exc.value.status_code == 429
    assert quota_exc.value.code == "ai_quota_exceeded"

    monkeypatch.setattr(
        analyzer, "_call_gemini_sync", lambda _p: SimpleNamespace(text="not-json")
    )
    with pytest.raises(AppException) as bad_json_exc:
        await analyzer.analyze_document_text(document_name="a.pdf", text="text")
    assert bad_json_exc.value.status_code == 502
    assert bad_json_exc.value.code == "ai_invalid_response"

    async def _slow(*_args, **_kwargs):
        await asyncio.sleep(0.2)

    monkeypatch.setattr("app.services.gemini_service.asyncio.to_thread", _slow)
    with pytest.raises(AppException) as timeout_exc:
        await analyzer.analyze_document_text(document_name="a.pdf", text="text")
    assert timeout_exc.value.status_code == 504
    assert timeout_exc.value.code == "ai_timeout"


# ---------------------------------------------------------------------------
# Caching invariant: never re-call Gemini when completed analysis exists
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_analyze_document_returns_cached_without_calling_gemini() -> None:
    now = datetime.now(timezone.utc)
    doc_id, firm_id, case_id, user_id = uuid4(), uuid4(), uuid4(), uuid4()

    priv = ec.generate_private_key(ec.SECP256R1())
    jwk = json.loads(ECAlgorithm.to_jwk(priv.public_key()))
    jwk.update({"kid": "kid-doc", "use": "sig", "alg": "ES256"})
    verifier = SupabaseJwtVerifier(
        _test_settings(supabase_jwt_audience="authenticated", supabase_jwt_algorithms="ES256"),
        jwks_fetcher=AsyncMock(return_value={"keys": [jwk]}),
    )
    epoch_now = int(time.time())
    token = jwt.encode(
        {
            "iss": "https://example.supabase.co/auth/v1",
            "aud": "authenticated",
            "role": "authenticated",
            "sub": str(user_id),
            "email": "lawyer@example.com",
            "iat": epoch_now,
            "exp": epoch_now + 3600,
        },
        priv,
        algorithm="ES256",
        headers={"kid": "kid-doc"},
    )
    claims = await verifier.verify_token(token)

    doc_summary = DocumentSummaryResponse(
        id=doc_id, firm_id=firm_id, case_id=case_id, uploaded_by=user_id,
        storage_bucket="case-documents", original_filename="order.pdf",
        mime_type="application/pdf", file_size_bytes=1234, page_count=1,
        document_category="order", processing_status="ready", ocr_used=False,
        visibility="firm", latest_analysis_status="completed",
        created_at=now, updated_at=now,
    )
    cached_analysis = DocumentAnalysisResponse(
        id=uuid4(), firm_id=firm_id, case_id=case_id, document_id=doc_id,
        created_by=user_id, analysis_type="summary", provider="gemini",
        model_name="gemini-2.5-flash", prompt_version="doc_summary_v1",
        status="completed", summary="Cached summary", structured_output={},
        cached=True, created_at=now, updated_at=now,
    )

    class _FakeDb:
        @asynccontextmanager
        async def user_transaction(self, _claims):
            yield object()

        @asynccontextmanager
        async def system_transaction(self):
            yield object()

    fake_repo = MagicMock()
    fake_repo.get_document = AsyncMock(return_value=doc_summary)
    fake_repo.get_latest_completed_analysis = AsyncMock(return_value=cached_analysis)

    fake_gemini = MagicMock()
    fake_gemini.is_configured = True
    fake_gemini.analyze_document_text = AsyncMock()

    service = DocumentService(
        settings=_test_settings(gemini_api_key=SecretStr("fake-key")),
        db_manager=_FakeDb(),  # type: ignore[arg-type]
        storage_client=MagicMock(),
        gemini_analyzer=fake_gemini,
        document_repository=fake_repo,
    )

    result = await service.analyze_document(claims, document_id=doc_id, force=False)
    assert result.cached is True
    assert result.summary == "Cached summary"
    fake_gemini.analyze_document_text.assert_not_awaited()


# ---------------------------------------------------------------------------
# Route auth protection
# ---------------------------------------------------------------------------


def test_document_routes_require_bearer_auth() -> None:
    app = create_app(settings=_test_settings())
    cid, did = uuid4(), uuid4()
    with TestClient(app) as client:
        assert client.get(f"/api/v1/cases/{cid}/documents").status_code == 401
        assert (
            client.post(
                f"/api/v1/cases/{cid}/documents",
                files={"file": ("test.pdf", b"%PDF-1.4", "application/pdf")},
            ).status_code
            == 401
        )
        assert client.get(f"/api/v1/documents/{did}").status_code == 401
        assert client.get(f"/api/v1/documents/{did}/download").status_code == 401
        assert client.post(f"/api/v1/documents/{did}/analyze").status_code == 401
        assert client.delete(f"/api/v1/documents/{did}").status_code == 401
