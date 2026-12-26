"""Live Phase 7 End-to-End integration test for Pakistani Legal Corpus RAG:
- Real PDF import -> text extraction -> section chunking -> private `legal-references` Storage -> pgvector 768d Gemini embeddings
- Real Hybrid (pgvector + FTS) natural-language RAG queries (Roman Urdu & English) -> verified citations & session persistence
- Honest zero-hallucination refusal when corpus has no matching authentic source
- Cross-firm RLS isolation on imported legal references & downloads
- End-to-end Legal Research Agent (`/api/v1/agent/chat`) using hybrid RAG + linked `research_session_id`
- Complete cleanup of ephemeral Auth users, firms, DB rows, and Storage objects.
"""

from __future__ import annotations

import secrets
from uuid import UUID

import httpx
import pymupdf
import pytest

from app.config.settings import get_settings
from app.database.connection import DatabaseManager
from app.main import create_app
from app.services.legal_research_service import LEGAL_REFERENCES_BUCKET
from tests.integration.conftest import _cleanup_world

pytestmark = pytest.mark.integration


def _make_legal_circular_pdf(nonce: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    text = (
        f"SPECIAL COMMERCIAL CIRCULAR {nonce}\n\n"
        "Rule 14: Mandatory Pre-Litigation Mediation Notice\n"
        "Before instituting any commercial escrow dispute before the Islamabad "
        "Commercial Arbitration Desk, the claimant must serve a written 15-day "
        "pre-litigation mediation notice identifying the escrow receipt reference.\n\n"
        "Rule 15: Limitation and Electronic Service\n"
        "Electronic service via verified email shall constitute valid notice under "
        "this Special Circular for commercial recovery proceedings."
    )
    page.insert_textbox(pymupdf.Rect(72, 72, 520, 720), text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


async def test_live_phase7_legal_research_pdf_rag_agent_and_rls() -> None:
    settings = get_settings()
    if not (
        settings.is_database_configured
        and settings.is_supabase_configured
        and settings.is_supabase_admin_configured
        and settings.is_ai_configured
    ):
        pytest.skip("Full Supabase and GEMINI_API_KEY credentials required.")

    db = DatabaseManager(
        settings=settings.model_copy(
            update={"db_pool_min_size": 1, "db_pool_max_size": 3}
        )
    )
    app = create_app(settings=settings)
    await db.connect()
    app.state.db_manager = db

    base_url = settings.supabase_url.rstrip("/")
    anon_key = settings.supabase_anon_key.get_secret_value()
    secret_key = settings.supabase_service_role_key.get_secret_value()
    nonce = secrets.token_hex(4)

    user_ids: list[UUID] = []
    firm_ids: list[UUID] = []
    storage_objects: list[tuple[str, str]] = []

    async with httpx.AsyncClient(timeout=45.0) as http:
        try:
            async def _create_and_login(tag: str) -> tuple[UUID, str]:
                email = f"cdrag-{nonce}-{tag}@example.com"
                password = f"Rag!{secrets.token_urlsafe(16)}"
                create_resp = await http.post(
                    f"{base_url}/auth/v1/admin/users",
                    headers={"apikey": secret_key, "Content-Type": "application/json"},
                    json={
                        "email": email,
                        "password": password,
                        "email_confirm": True,
                        "user_metadata": {"full_name": f"RAG Lawyer {tag}"},
                    },
                )
                assert create_resp.status_code in (200, 201)
                uid = UUID(create_resp.json()["id"])
                user_ids.append(uid)

                token_resp = await http.post(
                    f"{base_url}/auth/v1/token?grant_type=password",
                    headers={"apikey": anon_key, "Content-Type": "application/json"},
                    json={"email": email, "password": password},
                )
                assert token_resp.status_code == 200
                return uid, token_resp.json()["access_token"]

            _uid_a, token_a = await _create_and_login("a")
            _uid_b, token_b = await _create_and_login("b")
            headers_a = {"Authorization": f"Bearer {token_a}"}
            headers_b = {"Authorization": f"Bearer {token_b}"}

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver", timeout=90.0
            ) as api:
                ba = await api.post("/api/v1/workspaces/bootstrap", headers=headers_a)
                bb = await api.post("/api/v1/workspaces/bootstrap", headers=headers_b)
                assert ba.status_code == 200 and bb.status_code == 200
                firm_ids.extend(
                    [
                        UUID(ba.json()["personal_firm_id"]),
                        UUID(bb.json()["personal_firm_id"]),
                    ]
                )

                # 1. User A imports a real legal PDF into private `legal-references` Storage
                pdf_bytes = _make_legal_circular_pdf(nonce)
                imp = await api.post(
                    "/api/v1/legal-research/documents/import",
                    headers=headers_a,
                    files={
                        "file": (
                            f"circular-{nonce}.pdf",
                            pdf_bytes,
                            "application/pdf",
                        )
                    },
                    data={
                        "source_title": f"Islamabad Commercial Circulars {nonce}",
                        "title": f"Special Commercial Circular {nonce}",
                        "source_type": "regulation",
                        "authority_level": "internal",
                        "citation_string": f"ICC-CIRC-{nonce}",
                        "court_name": "Islamabad Commercial Desk",
                    },
                )
                assert imp.status_code == 201, imp.text
                imp_body = imp.json()
                imported_doc_id = imp_body["id"]
                assert imp_body["has_file"] is True
                assert imp_body["is_global"] is False
                assert imp_body["chunk_count"] >= 1
                assert imp_body["embedded_chunk_count"] >= 1

                async with db.system_transaction() as conn:
                    sp = await conn.fetchval(
                        "SELECT storage_path FROM public.legal_documents WHERE id = $1",
                        UUID(imported_doc_id),
                    )
                    if sp:
                        storage_objects.append((LEGAL_REFERENCES_BUCKET, sp))

                # Signed download works for owner User A
                dl_a = await api.get(
                    f"/api/v1/legal-research/documents/{imported_doc_id}/download",
                    headers=headers_a,
                )
                assert dl_a.status_code == 200
                assert "token=" in dl_a.json()["signed_url"]

                # 2. Cross-tenant isolation: User B cannot view, download, or query User A's PDF
                assert (
                    await api.get(
                        f"/api/v1/legal-research/documents/{imported_doc_id}",
                        headers=headers_b,
                    )
                ).status_code == 404
                assert (
                    await api.get(
                        f"/api/v1/legal-research/documents/{imported_doc_id}/download",
                        headers=headers_b,
                    )
                ).status_code == 404

                # 3. Natural-language Roman Urdu RAG query against global Pakistan corpus (semantic!)
                rag_ur = await api.post(
                    "/api/v1/legal-research/rag/query",
                    headers=headers_a,
                    json={
                        "query": "Agar kisi ka cheque bounce ho jaye ya loan wapas na mile to kya saza hai?",
                        "limit": 5,
                    },
                )
                assert rag_ur.status_code == 200, rag_ur.text
                ur_body = rag_ur.json()
                assert ur_body["grounded"] is True
                assert ur_body["retrieval_mode"] == "hybrid"
                assert ur_body["session_id"] is not None
                assert len(ur_body["citations"]) >= 1
                assert any(
                    "489-F" in (c.get("section_ref") or "")
                    or "489-F" in (c.get("citation_text") or "")
                    for c in ur_body["citations"]
                )

                # 4. Semantic paraphrase query hitting User A's uploaded firm PDF
                rag_pdf = await api.post(
                    "/api/v1/legal-research/rag/query",
                    headers=headers_a,
                    json={
                        "query": f"Under Special Commercial Circular {nonce}, how many days written mediation notice must be served before an escrow dispute?",
                        "limit": 5,
                    },
                )
                assert rag_pdf.status_code == 200, rag_pdf.text
                pdf_body = rag_pdf.json()
                assert pdf_body["grounded"] is True
                assert "15" in pdf_body["answer"]
                assert any(
                    c["legal_document_id"] == imported_doc_id
                    for c in pdf_body["citations"]
                )

                # 5. Off-topic / ungrounded query refuses honestly without fake citations
                rag_none = await api.post(
                    "/api/v1/legal-research/rag/query",
                    headers=headers_a,
                    json={"query": "How do I bake a chocolate cake at 180 degrees Celsius?"},
                )
                assert rag_none.status_code == 200, rag_none.text
                none_body = rag_none.json()
                assert none_body["grounded"] is False
                assert none_body["citations"] == []

                # 6. End-to-end Legal Research Agent integration via /api/v1/agent/chat
                agent_res = await api.post(
                    "/api/v1/agent/chat",
                    headers=headers_a,
                    json={
                        "message": "Can police register a second FIR for the same criminal incident in Pakistan?"
                    },
                )
                assert agent_res.status_code == 200, agent_res.text
                ag_body = agent_res.json()
                assert ag_body["agent_name"] == "legal_research"
                assert ag_body["status"] == "completed"
                assert "PLD 2018 SC 595" in ag_body["structured_output"]["answer"] or any(
                    "PLD 2018 SC 595" in (r.get("subtitle") or r.get("title") or "")
                    for r in ag_body["structured_output"]["references"]
                )

                async with db.system_transaction() as conn:
                    linked_sess = await conn.fetchval(
                        "SELECT research_session_id FROM public.agent_runs WHERE id = $1",
                        UUID(ag_body["id"]),
                    )
                    assert linked_sess is not None

                # 7. Delete User A's firm legal PDF cleanly + verify sessions list
                sess_list = await api.get("/api/v1/legal-research/sessions", headers=headers_a)
                assert sess_list.status_code == 200
                assert sess_list.json()["total"] >= 3

                del_resp = await api.delete(
                    f"/api/v1/legal-research/documents/{imported_doc_id}",
                    headers=headers_a,
                )
                assert del_resp.status_code == 204
                storage_objects.clear()
        finally:
            await _cleanup_world(
                db,
                http,
                settings,
                firm_ids=firm_ids,
                user_ids=user_ids,
                storage_objects=storage_objects,
                global_source_ids=[],
            )
            await db.disconnect()
