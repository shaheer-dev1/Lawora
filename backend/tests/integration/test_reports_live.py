"""Live Phase 8 Reports & PDF Generation integration test against Supabase + Storage."""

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


def _make_order_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    text = (
        "IN THE ISLAMABAD HIGH COURT\n"
        "Writ Petition No. WP-2026-888\n"
        "Order Date: 2026-12-18\n"
        "Interim stay granted. Respondent shall submit reply within 14 days."
    )
    page.insert_textbox(pymupdf.Rect(72, 72, 520, 720), text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


async def test_live_phase8_pdf_report_preview_storage_download_and_permissions() -> None:
    settings = get_settings()
    if not (
        settings.is_database_configured
        and settings.is_supabase_configured
        and settings.is_supabase_admin_configured
    ):
        pytest.skip("Full Supabase credentials required.")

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
                email = f"cdrep-{nonce}-{tag}@example.com"
                password = f"Rep!{secrets.token_urlsafe(16)}"
                create_resp = await http.post(
                    f"{base_url}/auth/v1/admin/users",
                    headers={"apikey": secret_key, "Content-Type": "application/json"},
                    json={
                        "email": email,
                        "password": password,
                        "email_confirm": True,
                        "user_metadata": {"full_name": f"Report Lawyer {tag}"},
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

            uid_a, token_a = await _create_and_login("a")
            _uid_b, token_b = await _create_and_login("b")
            uid_l, token_l = await _create_and_login("lawyer")
            uid_v, token_v = await _create_and_login("viewer")
            headers_a = {"Authorization": f"Bearer {token_a}"}
            headers_b = {"Authorization": f"Bearer {token_b}"}
            headers_l = {"Authorization": f"Bearer {token_l}"}
            headers_v = {"Authorization": f"Bearer {token_v}"}

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver", timeout=60.0
            ) as api:
                ba = await api.post("/api/v1/workspaces/bootstrap", headers=headers_a)
                bb = await api.post("/api/v1/workspaces/bootstrap", headers=headers_b)
                bl = await api.post("/api/v1/workspaces/bootstrap", headers=headers_l)
                bv = await api.post("/api/v1/workspaces/bootstrap", headers=headers_v)
                assert all(r.status_code == 200 for r in (ba, bb, bl, bv))

                firm_a_personal = UUID(ba.json()["personal_firm_id"])
                firm_b = UUID(bb.json()["personal_firm_id"])
                firm_l_personal = UUID(bl.json()["personal_firm_id"])
                firm_v_personal = UUID(bv.json()["personal_firm_id"])
                firm_ids.extend([firm_a_personal, firm_b, firm_l_personal, firm_v_personal])

                # Create a shared firm workspace owned by User A and invite Lawyer (uid_l) + Viewer (uid_v)
                async with db.system_transaction() as conn:
                    firm_a = await conn.fetchval(
                        """
                        INSERT INTO public.law_firms (name, slug, workspace_type, owner_user_id)
                        VALUES ($1, $2, 'firm', $3)
                        RETURNING id
                        """,
                        f"Chambers {nonce}",
                        f"chambers-{nonce}",
                        uid_a,
                    )
                    firm_ids.append(firm_a)
                    await conn.execute(
                        """
                        INSERT INTO public.firm_memberships (firm_id, user_id, role, status, joined_at)
                        VALUES ($1, $2, 'owner', 'active', now()),
                               ($1, $3, 'lawyer', 'active', now()),
                               ($1, $4, 'viewer', 'active', now())
                        """,
                        firm_a,
                        uid_a,
                        uid_l,
                        uid_v,
                    )
                    await conn.execute(
                        """
                        INSERT INTO public.subscriptions (firm_id, plan_code, status)
                        VALUES ($1, 'firm', 'active')
                        """,
                        firm_a,
                    )
                    await conn.execute(
                        "UPDATE public.profiles SET default_firm_id = $1 WHERE id = ANY($2::uuid[])",
                        firm_a,
                        [uid_a, uid_l, uid_v],
                    )

                # 1. Seed full realistic case data for User A
                case_resp = await api.post(
                    "/api/v1/cases",
                    headers=headers_a,
                    json={
                        "title": f"Tariq Mehmood v. CDA {nonce}",
                        "case_number": f"WP-{nonce}",
                        "case_type": "constitutional",
                        "court_name": "Islamabad High Court",
                        "judge_name": "Justice S. Hasan",
                        "status": "open",
                        "priority": "high",
                        "new_client": {
                            "full_name": f"Tariq Mehmood {nonce}",
                            "phone": "+92-300-5550199",
                            "email": f"tariq-{nonce}@example.com",
                        },
                    },
                )
                assert case_resp.status_code == 201, case_resp.text
                case_id = case_resp.json()["id"]

                # Party + Timeline Event
                assert (
                    await api.post(
                        f"/api/v1/cases/{case_id}/parties",
                        headers=headers_a,
                        json={
                            "party_role": "respondent",
                            "full_name": "Capital Development Authority",
                        },
                    )
                ).status_code == 201
                assert (
                    await api.post(
                        f"/api/v1/cases/{case_id}/events",
                        headers=headers_a,
                        json={
                            "event_type": "filing",
                            "title": "Writ Petition Admitted",
                            "description": "Interim stay granted cleanly.",
                        },
                    )
                ).status_code == 201

                # Hearings: 1 completed + 1 upcoming scheduled
                now = datetime.now(timezone.utc).replace(microsecond=0)
                assert (
                    await api.post(
                        "/api/v1/hearings",
                        headers=headers_a,
                        json={
                            "case_id": case_id,
                            "title": "Preliminary Motion Hearing",
                            "hearing_type": "motion",
                            "court_name": "Islamabad High Court",
                            "scheduled_at": (now - timedelta(days=3)).isoformat(),
                            "status": "completed",
                            "outcome_summary": "Notice issued to respondents",
                        },
                    )
                ).status_code == 201
                assert (
                    await api.post(
                        "/api/v1/hearings",
                        headers=headers_a,
                        json={
                            "case_id": case_id,
                            "title": "Main Arguments Hearing",
                            "hearing_type": "arguments",
                            "court_name": "Islamabad High Court",
                            "scheduled_at": (now + timedelta(days=5)).isoformat(),
                        },
                    )
                ).status_code == 201

                # Tasks: 1 overdue pending + 1 completed done
                assert (
                    await api.post(
                        "/api/v1/tasks",
                        headers=headers_a,
                        json={
                            "case_id": case_id,
                            "title": "Prepare Written Synopsis",
                            "priority": "high",
                            "due_at": (now - timedelta(days=1)).isoformat(),
                            "status": "todo",
                        },
                    )
                ).status_code == 201
                assert (
                    await api.post(
                        "/api/v1/tasks",
                        headers=headers_a,
                        json={
                            "case_id": case_id,
                            "title": "File Power of Attorney",
                            "priority": "medium",
                            "status": "done",
                        },
                    )
                ).status_code == 201

                # Document + completed AI analysis + extracted entity
                up = await api.post(
                    f"/api/v1/cases/{case_id}/documents",
                    headers=headers_a,
                    files={
                        "file": (
                            f"stay_order_{nonce}.pdf",
                            _make_order_pdf(),
                            "application/pdf",
                        )
                    },
                    data={"document_category": "order", "visibility": "firm"},
                )
                assert up.status_code == 201, up.text
                doc_id = UUID(up.json()["id"])

                async with db.system_transaction() as conn:
                    sp = await conn.fetchval(
                        "SELECT storage_path FROM public.case_documents WHERE id = $1",
                        doc_id,
                    )
                    if sp:
                        storage_objects.append((CASE_DOCUMENTS_BUCKET, sp))
                    an_id = await conn.fetchval(
                        """
                        INSERT INTO public.document_analyses (
                            firm_id, case_id, document_id, created_by,
                            analysis_type, provider, model_name, prompt_version,
                            status, summary, structured_output
                        )
                        VALUES (
                            $1, $2, $3, $4, 'summary', 'gemini', 'gemini-3.5-flash-lite',
                            'doc_summary_v1', 'completed',
                            'Stay order prohibits adverse action pending reply.',
                            '{"extracted_facts":["Interim stay granted"], "obligations":[{"obligation":"File reply in 14 days"}]}'::jsonb
                        )
                        RETURNING id
                        """,
                        firm_a,
                        UUID(case_id),
                        doc_id,
                        uid_a,
                    )
                    await conn.execute(
                        """
                        INSERT INTO public.extracted_entities (
                            firm_id, case_id, document_id, analysis_id,
                            entity_type, entity_value
                        )
                        VALUES ($1, $2, $3, $4, 'court', 'Islamabad High Court')
                        """,
                        firm_a,
                        UUID(case_id),
                        doc_id,
                        an_id,
                    )

                # 2. Live Preview BEFORE saving (verifies no DB row inserted yet)
                prev_resp = await api.post(
                    "/api/v1/reports/preview",
                    headers=headers_a,
                    json={
                        "case_id": case_id,
                        "report_type": "case_summary",
                        "include_documents": True,
                        "include_ai_analysis": True,
                    },
                )
                assert prev_resp.status_code == 200, prev_resp.text
                prev_body = prev_resp.json()
                assert prev_body["page_count"] >= 1
                assert prev_body["summary_metrics"]["hearings_count"] == 2
                assert prev_body["summary_metrics"]["tasks_total"] == 2
                assert prev_body["summary_metrics"]["tasks_done"] == 1
                assert prev_body["summary_metrics"]["tasks_overdue"] == 1
                assert prev_body["summary_metrics"]["documents_count"] == 1
                assert prev_body["summary_metrics"]["analyses_count"] == 1
                assert prev_body["summary_metrics"]["events_count"] >= 2
                first_png = base64.b64decode(prev_body["preview_pages"][0]["image_base64"])
                assert first_png.startswith(b"\x89PNG")
                assert (await api.get("/api/v1/reports", headers=headers_a)).json()["total"] == 0

                # 3. Generate & Save Case Report PDF to private Supabase Storage
                gen_resp = await api.post(
                    "/api/v1/reports",
                    headers=headers_a,
                    json={
                        "case_id": case_id,
                        "report_type": "case_summary",
                        "visibility": "firm",
                        "custom_notes": "Prepared for senior counsel review.",
                    },
                )
                assert gen_resp.status_code == 201, gen_resp.text
                rep_body = gen_resp.json()
                report_id = rep_body["id"]

                async with db.system_transaction() as conn:
                    rep_sp = await conn.fetchval(
                        "SELECT storage_path FROM public.generated_reports WHERE id = $1",
                        UUID(report_id),
                    )
                    assert rep_sp is not None
                    storage_objects.append((GENERATED_REPORTS_BUCKET, rep_sp))

                # 4. Preview saved PDF directly from Storage + download real PDF bytes
                saved_prev = await api.get(
                    f"/api/v1/reports/{report_id}/preview",
                    headers=headers_a,
                )
                assert saved_prev.status_code == 200
                assert saved_prev.json()["page_count"] >= 1

                dl_resp = await api.get(
                    f"/api/v1/reports/{report_id}/download",
                    headers=headers_a,
                )
                assert dl_resp.status_code == 200
                signed_url = dl_resp.json()["signed_url"]
                pdf_http = await http.get(signed_url)
                assert pdf_http.status_code == 200
                assert pdf_http.content.startswith(b"%PDF")

                # Verify real DB details inside downloaded PDF text!
                parsed_pdf = pymupdf.open(stream=pdf_http.content, filetype="pdf")
                extracted_pdf_text = "\n".join(p.get_text() for p in parsed_pdf)
                parsed_pdf.close()
                assert f"Tariq Mehmood {nonce}" in extracted_pdf_text
                assert "Notice issued to respondents" in extracted_pdf_text
                assert "Prepare Written Synopsis" in extracted_pdf_text
                assert "File Power of Attorney" in extracted_pdf_text
                assert f"stay_order_{nonce}.pdf" in extracted_pdf_text
                assert "Stay order prohibits adverse action pending reply." in extracted_pdf_text

                # 5. Permissions & Tenant Isolation checks
                # Unrelated User B sees nothing and gets 404
                assert (await api.get("/api/v1/reports", headers=headers_b)).json()["total"] == 0
                assert (await api.get(f"/api/v1/reports/{report_id}", headers=headers_b)).status_code == 404
                assert (await api.get(f"/api/v1/reports/{report_id}/download", headers=headers_b)).status_code == 404
                assert (
                    await api.post(
                        "/api/v1/reports",
                        headers=headers_b,
                        json={"case_id": case_id, "report_type": "case_summary"},
                    )
                ).status_code == 404

                # Read-only Viewer (uid_v) can read shared firm report, CANNOT generate or delete
                assert (await api.get(f"/api/v1/reports/{report_id}", headers=headers_v)).status_code == 200
                assert (
                    await api.post(
                        "/api/v1/reports",
                        headers=headers_v,
                        json={"case_id": case_id, "report_type": "case_summary"},
                    )
                ).status_code == 403

                # Same-firm Lawyer (uid_l) can generate a `private` report invisible to Owner A
                priv_rep = await api.post(
                    "/api/v1/reports",
                    headers=headers_l,
                    json={
                        "case_id": case_id,
                        "report_type": "client_update",
                        "visibility": "private",
                        "title": f"Private Lawyer Note {nonce}",
                    },
                )
                assert priv_rep.status_code == 201, priv_rep.text
                priv_id = priv_rep.json()["id"]
                async with db.system_transaction() as conn:
                    priv_sp = await conn.fetchval(
                        "SELECT storage_path FROM public.generated_reports WHERE id = $1",
                        UUID(priv_id),
                    )
                    if priv_sp:
                        storage_objects.append((GENERATED_REPORTS_BUCKET, priv_sp))
                assert (await api.get(f"/api/v1/reports/{priv_id}", headers=headers_a)).status_code == 404

                # Same-firm Lawyer CANNOT generate `firm_activity` (403)
                assert (
                    await api.post(
                        "/api/v1/reports",
                        headers=headers_l,
                        json={"report_type": "firm_activity"},
                    )
                ).status_code == 403

                # 6. Delete report cleans up DB row + Storage object
                assert (
                    await api.delete(f"/api/v1/reports/{report_id}", headers=headers_a)
                ).status_code == 204
                storage_objects = [
                    pair for pair in storage_objects if pair[1] != rep_sp
                ]
                assert (await api.get(f"/api/v1/reports/{report_id}", headers=headers_a)).status_code == 404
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
