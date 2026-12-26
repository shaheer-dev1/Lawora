"""Unified Full-Application End-to-End integration test across Phases 1-8.

Executes a complete realistic user journey against live Supabase PostgreSQL,
Supabase Auth, private Storage buckets, and real Gemini LLM + Embeddings:
  1. Login & idempotent workspace bootstrap
  2. Client + Case + Party + Timeline Event creation
  3. PDF Upload + Text Extraction + Real Gemini Document Analysis + Caching
  4. Hearing creation/rescheduling, Tasks, Calendar agenda, and In-App Reminders
  5. Multi-Agent Central Orchestrator (Document Intelligence, Deadline Monitoring,
     Case Planning & Drafting with Human Approval execution)
  6. Legal Research Hybrid RAG (Semantic pgvector + FTS + Verified Citations)
  7. ReportLab PDF Preview + Save to private Storage + Signed Download verification
  8. Complete teardown of all temporary records and Storage blobs.
"""

from __future__ import annotations

import base64
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

import httpx
import pymupdf
import pytest

from app.config.settings import get_settings
from app.database.connection import DatabaseManager
from app.main import create_app
from app.services.storage_service import (
    CASE_DOCUMENTS_BUCKET,
    GENERATED_REPORTS_BUCKET,
)
from tests.integration.conftest import _cleanup_world

pytestmark = pytest.mark.integration


def _make_contract_pdf(nonce: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    text = (
        f"COMMERCIAL SUPPLY AGREEMENT {nonce}\n"
        "Parties: Crescent Textiles (Buyer) & Al-Madina Logistics (Supplier).\n"
        "Date: 2026-12-01 | Amount: PKR 2,500,000.\n"
        "Clause 5: Supplier shall deliver cotton yarn bales by 2027-01-10.\n"
        "Clause 7: Failure to deliver entitles Buyer to compensation under Section 73 "
        "of the Contract Act, 1872."
    )
    page.insert_textbox(pymupdf.Rect(72, 72, 520, 720), text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


async def test_full_application_end_to_end_journey() -> None:
    settings = get_settings()
    if not (
        settings.is_database_configured
        and settings.is_supabase_configured
        and settings.is_supabase_admin_configured
        and settings.is_ai_configured
    ):
        pytest.skip("Full Supabase and GEMINI_API_KEY credentials required for E2E test.")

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
            # 1. Signup & Auth login + Workspace Bootstrap
            email = f"cde2e-{nonce}@example.com"
            password = f"E2e!{secrets.token_urlsafe(16)}"
            cr = await http.post(
                f"{base_url}/auth/v1/admin/users",
                headers={"apikey": secret_key, "Content-Type": "application/json"},
                json={
                    "email": email,
                    "password": password,
                    "email_confirm": True,
                    "user_metadata": {"full_name": f"E2E Advocate {nonce}"},
                },
            )
            assert cr.status_code in (200, 201)
            uid = UUID(cr.json()["id"])
            user_ids.append(uid)

            tok_resp = await http.post(
                f"{base_url}/auth/v1/token?grant_type=password",
                headers={"apikey": anon_key, "Content-Type": "application/json"},
                json={"email": email, "password": password},
            )
            assert tok_resp.status_code == 200
            headers = {"Authorization": f"Bearer {tok_resp.json()['access_token']}"}

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver", timeout=120.0
            ) as api:
                # Diagnostics
                assert (await api.get("/")).status_code == 200
                assert (await api.get("/api/v1/health/database")).json()["connected"] is True

                # Auth /me + Idempotent bootstrap
                boot = await api.post("/api/v1/workspaces/bootstrap", headers=headers)
                assert boot.status_code == 200
                firm_id = UUID(boot.json()["personal_firm_id"])
                firm_ids.append(firm_id)
                me = await api.get("/api/v1/auth/me", headers=headers)
                assert me.status_code == 200
                assert me.json()["email"] == email

                # 2. Case & Client Creation + Party + Timeline Event
                cl = await api.post(
                    "/api/v1/clients",
                    headers=headers,
                    json={
                        "full_name": f"Crescent Textiles {nonce}",
                        "client_type": "organization",
                        "phone": "+92-300-7778899",
                    },
                )
                assert cl.status_code == 201
                client_id = cl.json()["id"]

                case_r = await api.post(
                    "/api/v1/cases",
                    headers=headers,
                    json={
                        "title": f"Crescent v. Al-Madina Logistics {nonce}",
                        "case_number": f"E2E-{nonce}",
                        "primary_client_id": client_id,
                        "case_type": "civil",
                        "court_name": "Civil Court Lahore",
                        "status": "open",
                        "priority": "high",
                    },
                )
                assert case_r.status_code == 201
                case_id = case_r.json()["id"]

                assert (
                    await api.post(
                        f"/api/v1/cases/{case_id}/parties",
                        headers=headers,
                        json={"party_role": "defendant", "full_name": "Al-Madina Logistics"},
                    )
                ).status_code == 201
                assert (
                    await api.post(
                        f"/api/v1/cases/{case_id}/events",
                        headers=headers,
                        json={"event_type": "filing", "title": "Recovery Suit Filed"},
                    )
                ).status_code == 201

                # 3. Document Upload & Real Gemini Analysis + Cache Check
                up = await api.post(
                    f"/api/v1/cases/{case_id}/documents",
                    headers=headers,
                    files={
                        "file": (
                            f"supply_agreement_{nonce}.pdf",
                            _make_contract_pdf(nonce),
                            "application/pdf",
                        )
                    },
                    data={"document_category": "contract", "visibility": "firm"},
                )
                assert up.status_code == 201
                doc_id = up.json()["id"]

                async with db.system_transaction() as conn:
                    sp = await conn.fetchval(
                        "SELECT storage_path FROM public.case_documents WHERE id = $1",
                        UUID(doc_id),
                    )
                    if sp:
                        storage_objects.append((CASE_DOCUMENTS_BUCKET, sp))

                an1 = await api.post(
                    f"/api/v1/documents/{doc_id}/analyze",
                    headers=headers,
                    json={"analysis_type": "summary", "force": False},
                )
                assert an1.status_code == 200, an1.text
                assert an1.json()["status"] == "completed"
                assert an1.json()["cached"] is False

                an2 = await api.post(
                    f"/api/v1/documents/{doc_id}/analyze",
                    headers=headers,
                    json={"analysis_type": "summary", "force": False},
                )
                assert an2.status_code == 200
                assert an2.json()["cached"] is True

                # 4. Hearings, Calendar, Tasks, and Reminders
                h_dt = (datetime.now(timezone.utc) + timedelta(days=3)).replace(microsecond=0)
                h_r = await api.post(
                    "/api/v1/hearings",
                    headers=headers,
                    json={
                        "case_id": case_id,
                        "title": "Preliminary Contract Arguments",
                        "court_name": "Civil Court Lahore",
                        "scheduled_at": h_dt.isoformat(),
                    },
                )
                assert h_r.status_code == 201
                hearing_id = h_r.json()["id"]

                t_r = await api.post(
                    "/api/v1/tasks",
                    headers=headers,
                    json={
                        "case_id": case_id,
                        "hearing_id": hearing_id,
                        "title": "Collect delivery challans",
                        "priority": "high",
                        "due_at": (h_dt - timedelta(days=1)).isoformat(),
                    },
                )
                assert t_r.status_code == 201
                task_id = t_r.json()["id"]

                rem_r = await api.post(
                    "/api/v1/reminders",
                    headers=headers,
                    json={
                        "case_id": case_id,
                        "hearing_id": hearing_id,
                        "title": "Call Crescent Textiles witness",
                        "remind_at": (h_dt - timedelta(hours=12)).isoformat(),
                    },
                )
                assert rem_r.status_code == 201

                cal = await api.get(
                    "/api/v1/schedule/calendar",
                    params={
                        "date_from": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
                        "date_to": (datetime.now(timezone.utc) + timedelta(days=10)).isoformat(),
                    },
                    headers=headers,
                )
                assert cal.status_code == 200, cal.text
                assert len(cal.json()["hearings"]) == 1
                assert len(cal.json()["tasks"]) == 1
                assert len(cal.json()["pending_reminders"]) == 1

                # 5. Multi-Agent AI Workflows (Document + Orchestrator + Planning Approval)
                doc_chat = await api.post(
                    "/api/v1/agent/chat",
                    headers=headers,
                    json={
                        "message": "Summarize the delivery date and compensation clause in this PDF.",
                        "case_id": case_id,
                        "document_id": doc_id,
                    },
                )
                assert doc_chat.status_code == 200, doc_chat.text
                assert doc_chat.json()["agent_name"] == "document_intelligence"
                doc_out = doc_chat.json()["structured_output"]
                combined_doc_text = " ".join(
                    [
                        doc_out.get("answer", ""),
                        *doc_out.get("key_points", []),
                        *doc_out.get("important_dates", []),
                        *doc_out.get("obligations", []),
                    ]
                ).lower()
                assert any(tok in combined_doc_text for tok in ("crescent", "al-madina", "cotton")), doc_out
                assert any(
                    tok in combined_doc_text
                    for tok in ("2,500,000", "2.5", "2027-01-10", "january 10", "section 73", "73")
                ), doc_out

                orch = await api.post(
                    "/api/v1/agent/chat",
                    headers=headers,
                    json={
                        "message": "Mere case ki details check karo, uploaded documents analyze karo aur next hearing se pehle mujhe kya prepare karna chahiye batao.",
                        "case_id": case_id,
                    },
                )
                assert orch.status_code == 200, orch.text
                assert orch.json()["agent_name"] == "orchestrator"
                assert len(orch.json()["structured_output"]["agent_contributions"]) >= 2

                plan = await api.post(
                    "/api/v1/agent/chat",
                    headers=headers,
                    json={
                        "message": "Draft a short breach notice and propose creating a follow-up task to verify challans.",
                        "case_id": case_id,
                    },
                )
                assert plan.status_code == 200, plan.text
                assert plan.json()["structured_output"]["is_ai_draft"] is True
                if plan.json()["approvals"]:
                    approval = plan.json()["approvals"][0]
                    ap_id = approval["id"]
                    dec = await api.post(
                        f"/api/v1/agent/approvals/{ap_id}/decide",
                        headers=headers,
                        json={"decision": "approved"},
                    )
                    assert dec.status_code == 200, dec.text
                    assert dec.json()["status"] == "approved"
                    if approval["action_type"] == "create_task":
                        assert (await api.get("/api/v1/tasks", headers=headers)).json()["total"] == 2
                    elif approval["action_type"] == "create_reminder":
                        assert (await api.get("/api/v1/reminders", headers=headers)).json()["total"] == 2
                    elif approval["action_type"] == "save_case_note":
                        assert len((await api.get(f"/api/v1/cases/{case_id}", headers=headers)).json()["events"]) >= 2

                # Complete first task cleanly
                assert (
                    await api.patch(
                        f"/api/v1/tasks/{task_id}",
                        headers=headers,
                        json={"status": "done"},
                    )
                ).status_code == 200

                # 6. Legal Research Semantic + FTS Hybrid RAG
                rag = await api.post(
                    "/api/v1/legal-research/rag/query",
                    headers=headers,
                    json={
                        "query": "Agar kisi ka cheque bounce ho jaye ya loan wapas na mile to kya saza hai?",
                        "case_id": case_id,
                    },
                )
                assert rag.status_code == 200, rag.text
                assert rag.json()["grounded"] is True
                assert rag.json()["retrieval_mode"] in ("hybrid", "vector", "fts")
                assert len(rag.json()["citations"]) >= 1

                # 7. PDF Report Preview, Save, Download & Real Data Check
                prev = await api.post(
                    "/api/v1/reports/preview",
                    headers=headers,
                    json={"case_id": case_id, "report_type": "case_summary"},
                )
                assert prev.status_code == 200
                assert prev.json()["page_count"] >= 1
                assert base64.b64decode(prev.json()["preview_pages"][0]["image_base64"]).startswith(b"\x89PNG")

                gen = await api.post(
                    "/api/v1/reports",
                    headers=headers,
                    json={"case_id": case_id, "report_type": "case_summary"},
                )
                assert gen.status_code == 201
                rep_id = gen.json()["id"]

                async with db.system_transaction() as conn:
                    rep_sp = await conn.fetchval(
                        "SELECT storage_path FROM public.generated_reports WHERE id = $1",
                        UUID(rep_id),
                    )
                    if rep_sp:
                        storage_objects.append((GENERATED_REPORTS_BUCKET, rep_sp))

                dl = await api.get(f"/api/v1/reports/{rep_id}/download", headers=headers)
                assert dl.status_code == 200
                pdf_dl = await http.get(dl.json()["signed_url"])
                assert pdf_dl.status_code == 200
                pdf_doc = pymupdf.open(stream=pdf_dl.content, filetype="pdf")
                pdf_txt = " ".join(" ".join(p.get_text() for p in pdf_doc).split())
                pdf_doc.close()
                assert f"Crescent Textiles {nonce}" in pdf_txt
                assert "Preliminary Contract Arguments" in pdf_txt
                assert "Collect delivery challans" in pdf_txt
                assert f"supply_agreement_{nonce}.pdf" in pdf_txt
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
