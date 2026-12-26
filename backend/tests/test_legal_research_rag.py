from __future__ import annotations

import json
import math
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr

from app.config.settings import Settings
from app.core.exceptions import AppException
from app.core.security import _VERIFIED_SENTINEL, VerifiedJwtClaims
from app.main import create_app
from app.orchestrator.central_orchestrator import detect_required_agents, route_intent
from app.repositories.legal_research_repository import fuse_hybrid_rankings
from app.schemas.legal_research import HybridLegalMatch, LegalRagQueryRequest
from app.services.embedding_service import (
    GeminiEmbeddingClient,
    format_pgvector,
    l2_normalize,
)
from app.services.legal_research_service import LegalResearchService
from app.utils.legal_chunker import chunk_legal_text


def _settings(**overrides) -> Settings:
    values = {
        "app_env": "test",
        "supabase_url": "https://example.supabase.co",
        "supabase_anon_key": SecretStr("sb_publishable_test"),
        "gemini_api_key": None,
        "gemini_model": "gemini-3.5-flash-lite",
        "gemini_embedding_model": "gemini-embedding-001",
        "gemini_embedding_dimensions": 768,
        "gemini_timeout_seconds": 5.0,
    }
    values.update(overrides)
    return Settings(**values)


def _claims() -> VerifiedJwtClaims:
    return VerifiedJwtClaims(
        sub=uuid4(),
        email="lawyer@example.com",
        email_verified=True,
        role="authenticated",
        issuer="https://example.supabase.co/auth/v1",
        audience="authenticated",
        expires_at=9999999999,
        _sentinel=_VERIFIED_SENTINEL,
    )


def test_l2_normalize_and_format_pgvector() -> None:
    normed = l2_normalize([3.0, 4.0])
    assert math.isclose(math.sqrt(sum(v * v for v in normed)), 1.0, rel_tol=1e-6)
    literal = format_pgvector(normed)
    assert literal.startswith("[0.6000000,0.8000000]")

    with pytest.raises(ValueError):
        format_pgvector([float("nan"), 1.0])


@pytest.mark.asyncio
async def test_gemini_embedding_client_errors_and_normalization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unconf = GeminiEmbeddingClient(_settings(gemini_api_key=None))
    with pytest.raises(AppException) as e1:
        await unconf.embed_query("breach of contract")
    assert e1.value.status_code == 503
    assert e1.value.code == "ai_not_configured"

    client = GeminiEmbeddingClient(
        _settings(gemini_api_key=SecretStr("fake-key"), gemini_embedding_dimensions=128)
    )
    monkeypatch.setattr(
        client,
        "_call_sync",
        lambda *_a: (_ for _ in ()).throw(RuntimeError("429 RESOURCE_EXHAUSTED")),
    )
    with pytest.raises(AppException) as e2:
        await client.embed_query("contract")
    assert e2.value.status_code == 429

    monkeypatch.setattr(
        client,
        "_call_sync",
        lambda *_a: SimpleNamespace(embeddings=[SimpleNamespace(values=[1.0, 2.0])]),
    )
    with pytest.raises(AppException) as e3:
        await client.embed_query("contract")
    assert e3.value.status_code == 502

    monkeypatch.setattr(
        client,
        "_call_sync",
        lambda texts, _tt: SimpleNamespace(
            embeddings=[SimpleNamespace(values=[1.0] * 128) for _ in texts]
        ),
    )
    vec = await client.embed_query("cheque dishonour 489-F")
    assert len(vec) == 128
    assert math.isclose(sum(v * v for v in vec), 1.0, rel_tol=1e-6)


def test_chunk_legal_text_preserves_sections_and_pages() -> None:
    raw = (
        "[Page 1]\nSection 73 Compensation for loss caused by breach\n"
        "When a contract has been broken, compensation naturally arising may be recovered.\n\n"
        "[Page 2]\nSection 74 Liquidated damages and penalty\n"
        + ("Reasonable compensation not exceeding the stipulated penalty. " * 25)
    )
    chunks = chunk_legal_text(raw, max_chars=450, overlap_chars=60)
    assert len(chunks) >= 3
    assert any(c.section_ref == "Page 1" for c in chunks)
    assert any(c.section_ref == "Page 2" for c in chunks)
    assert all(len(c.content) <= 460 for c in chunks)


def test_fuse_hybrid_rankings_filters_low_similarity_and_boosts_hybrid_hits() -> None:
    doc_a, doc_b, doc_noise = uuid4(), uuid4(), uuid4()
    chk_a, chk_b, chk_noise = uuid4(), uuid4(), uuid4()
    src_id = uuid4()

    def _row(doc_id, chunk_id, title, *, vscore=0.0, fscore=0.0):
        return {
            "legal_document_id": doc_id,
            "legal_chunk_id": chunk_id,
            "source_id": src_id,
            "firm_id": None,
            "title": title,
            "citation_string": "Act",
            "source_title": "Pakistan Code",
            "source_type": "statute",
            "authority_level": "statutory",
            "jurisdiction": "Pakistan",
            "court_name": None,
            "section_ref": "Section 489-F",
            "heading": title,
            "snippet": f"Snippet for {title}",
            "vector_score": vscore,
            "fts_score": fscore,
        }

    ranked = fuse_hybrid_rankings(
        vector_rows=[
            _row(doc_b, chk_b, "Doc B (Vector only)", vscore=0.71),
            _row(doc_a, chk_a, "Doc A (Both)", vscore=0.69),
            _row(doc_noise, chk_noise, "Noise Mars", vscore=0.42),
        ],
        fts_rows=[
            _row(doc_a, chk_a, "Doc A (Both)", fscore=0.55),
        ],
        limit=5,
        min_vector_similarity=0.56,
    )
    assert len(ranked) == 2
    assert all(r.legal_document_id != doc_noise for r in ranked)
    assert ranked[0].legal_document_id == doc_a
    assert ranked[0].retrieval_method == "hybrid"
    assert ranked[1].retrieval_method == "vector"


class _FakeDb:
    def __init__(self, firm_id):
        self.firm_id = firm_id

    @asynccontextmanager
    async def user_transaction(self, _claims):
        yield SimpleNamespace()

    @asynccontextmanager
    async def system_transaction(self):
        yield SimpleNamespace()


class _FakeCasesRepo:
    def __init__(self, firm_id):
        self._firm_id = firm_id

    async def resolve_default_firm_id(self, _conn, *, user_id):
        return self._firm_id


class _FakeLegalRepo:
    def __init__(self, matches):
        self._matches = matches
        self.saved = []

    async def search_chunks_hybrid(self, *_a, **_kw):
        return self._matches

    async def save_research_session(self, _conn, **kw):
        self.saved.append(kw)
        return uuid4()


@pytest.mark.asyncio
async def test_rag_query_returns_honest_no_source_without_llm_hallucination(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    firm_id = uuid4()
    repo = _FakeLegalRepo([])
    emb = GeminiEmbeddingClient(_settings(gemini_api_key=SecretStr("fake")))
    monkeypatch.setattr(emb, "embed_query", lambda _q: _async_val([0.1] * 768))

    svc = LegalResearchService(
        db_manager=_FakeDb(firm_id),  # type: ignore[arg-type]
        repository=repo,  # type: ignore[arg-type]
        case_repository=_FakeCasesRepo(firm_id),  # type: ignore[arg-type]
        embedding_client=emb,
        settings=_settings(gemini_api_key=SecretStr("fake")),
    )
    called_llm = False

    async def _never_call(**_kw):
        nonlocal called_llm
        called_llm = True
        return {}

    monkeypatch.setattr(svc, "_generate_rag_answer", _never_call)

    res = await svc.rag_query(
        _claims(),
        LegalRagQueryRequest(query="Agar kisi ne space ship license break kiya to kya qanooni saza hai?"),
    )
    assert called_llm is False
    assert res.grounded is False
    assert res.citations == []
    assert "maujood nahi" in res.answer.lower() or "no matching" in res.answer.lower()


@pytest.mark.asyncio
async def test_rag_query_drops_unverified_citation_indices(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    firm_id = uuid4()
    match = HybridLegalMatch(
        legal_document_id=uuid4(),
        legal_chunk_id=uuid4(),
        source_id=uuid4(),
        title="PPC Cheque Offence",
        citation_string="PPC 1860 Section 489-F",
        source_title="Pakistan Penal Code, 1860",
        source_type="statute",
        authority_level="statutory",
        jurisdiction="Pakistan",
        is_global=True,
        section_ref="Section 489-F",
        heading="Dishonestly issuing a cheque",
        snippet="Dishonestly issuing a cheque for repayment of a loan carries up to 3 years.",
        retrieval_method="hybrid",
        vector_score=0.72,
        fts_score=0.51,
        hybrid_score=0.78,
    )
    repo = _FakeLegalRepo([match])
    emb = GeminiEmbeddingClient(_settings(gemini_api_key=SecretStr("fake")))
    monkeypatch.setattr(emb, "embed_query", lambda _q: _async_val([0.1] * 768))

    svc = LegalResearchService(
        db_manager=_FakeDb(firm_id),  # type: ignore[arg-type]
        repository=repo,  # type: ignore[arg-type]
        case_repository=_FakeCasesRepo(firm_id),  # type: ignore[arg-type]
        embedding_client=emb,
        settings=_settings(gemini_api_key=SecretStr("fake")),
    )

    async def _fake_llm(**_kw):
        return {
            "answer": "Section 489-F PPC applies to dishonestly issued cheques.",
            "key_points": ["Imprisonment up to 3 years, fine, or both."],
            "relevant_sections": ["Section 489-F PPC"],
            "insufficient_evidence": False,
            "citations": [
                {
                    "source_idx": 0,
                    "section_ref": "Section 489-F",
                    "quoted_excerpt": "Dishonestly issuing a cheque for repayment of a loan",
                    "relevance_reason": "Directly defines offence.",
                },
                {
                    "source_idx": 99,  # Out-of-range index must be stripped!
                    "section_ref": "Fake Section 999",
                    "quoted_excerpt": "Fabricated citation",
                    "relevance_reason": "Invalid.",
                },
            ],
            "warnings": ["Verify with official Pakistan Code."],
        }

    monkeypatch.setattr(svc, "_generate_rag_answer", _fake_llm)

    res = await svc.rag_query(
        _claims(),
        LegalRagQueryRequest(query="What law covers a dishonoured loan cheque in Pakistan?"),
    )
    assert res.grounded is True
    assert len(res.citations) == 1
    assert res.citations[0].section_ref == "Section 489-F"
    assert res.citations[0].verification_status == "verified"
    assert res.session_id is not None


async def _async_val(v):
    return v


def test_legal_research_routes_require_jwt() -> None:
    app = create_app(settings=_settings())
    transport = httpx.ASGITransport(app=app)

    async def _run():
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            r1 = await c.post("/api/v1/legal-research/rag/query", json={"query": "Contract breach"})
            r2 = await c.get("/api/v1/legal-research/sessions")
            r3 = await c.get(f"/api/v1/legal-research/documents/{uuid4()}/download")
            r4 = await c.delete(f"/api/v1/legal-research/documents/{uuid4()}")
            return [r1.status_code, r2.status_code, r3.status_code, r4.status_code]

    import asyncio

    codes = asyncio.run(_run())
    assert codes == [401, 401, 401, 401]


def test_legal_research_intent_routing_supports_roman_urdu_and_legal_topics() -> None:
    assert route_intent("Agar kisi ka cheque bounce ho jaye to kya saza hai?") == "legal_research"
    assert route_intent("Can police register a second FIR for the same occurrence?") == "legal_research"
    assert detect_required_agents(
        "Check contract breach provisions and tell me what to prepare before next hearing"
    ) == ["legal_research", "deadline_monitoring", "case_planning_drafting"]
