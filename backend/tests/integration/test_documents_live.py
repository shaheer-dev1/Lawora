"""Live Phase 4 Document Management integration test against Supabase Storage + RLS."""

from __future__ import annotations

import secrets
from uuid import UUID

import fitz
import httpx
import pytest

from app.config.settings import get_settings
from app.database.connection import DatabaseManager
from app.main import create_app
from tests.integration.conftest import _cleanup_world

pytestmark = pytest.mark.integration


def _make_sample_pdf() -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "Lawora Phase 4 Live Test Order.\n"
        "Court: Islamabad High Court.\n"
        "Case No: WP-2026-999.\n"
        "Respondent shall submit a written reply by 2027-02-15.",
    )
    data = doc.tobytes()
    doc.close()
    return data


async def test_live_document_upload_download_rls_and_cleanup() -> None:
    settings = get_settings()
    if not (
        settings.is_database_configured
        and settings.is_supabase_configured
        and settings.is_supabase_admin_configured
    ):
        pytest.skip("Full Supabase credentials required.")

    db = DatabaseManager(
        settings=settings.model_copy(
            update={"db_pool_min_size": 1, "db_pool_max_size": 2}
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

    async with httpx.AsyncClient(timeout=25.0) as http:
        try:
            async def _create_and_login(tag: str) -> tuple[UUID, str]:
                email = f"cddoc-{nonce}-{tag}@example.com"
                password = f"Docs!{secrets.token_urlsafe(16)}"
                create_resp = await http.post(
                    f"{base_url}/auth/v1/admin/users",
                    headers={"apikey": secret_key, "Content-Type": "application/json"},
                    json={
                        "email": email,
                        "password": password,
                        "email_confirm": True,
                        "user_metadata": {"full_name": f"Doc Lawyer {tag}"},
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
                transport=transport, base_url="http://testserver"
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

                case_resp = await api.post(
                    "/api/v1/cases",
                    headers=headers_a,
                    json={"title": f"Doc Test Case {nonce}", "case_type": "writ"},
                )
                assert case_resp.status_code == 201
                case_a_id = case_resp.json()["id"]

                # Reject non-PDF upload
                bad_resp = await api.post(
                    f"/api/v1/cases/{case_a_id}/documents",
                    headers=headers_a,
                    files={"file": ("notes.txt", b"hello world", "text/plain")},
                )
                assert bad_resp.status_code == 400

                # Upload real generated PDF
                pdf_bytes = _make_sample_pdf()
                up_resp = await api.post(
                    f"/api/v1/cases/{case_a_id}/documents",
                    headers=headers_a,
                    files={"file": ("court_order.pdf", pdf_bytes, "application/pdf")},
                    data={"document_category": "order", "visibility": "firm"},
                )
                assert up_resp.status_code == 201, up_resp.text
                uploaded = up_resp.json()
                doc_id = uploaded["id"]
                assert uploaded["processing_status"] == "ready"
                assert uploaded["page_count"] == 1
                assert uploaded["document_category"] == "order"
                assert uploaded["extracted_text_preview"] is not None

                # Capture storage_path for fallback teardown safety
                async with db.system_transaction() as conn:
                    row = await conn.fetchrow(
                        "SELECT storage_bucket, storage_path FROM public.case_documents WHERE id = $1",
                        UUID(doc_id),
                    )
                    assert row is not None
                    storage_path = row["storage_path"]
                    storage_objects.append((row["storage_bucket"], storage_path))

                # List & detail for User A
                list_a = await api.get(
                    f"/api/v1/cases/{case_a_id}/documents", headers=headers_a
                )
                assert list_a.status_code == 200
                assert list_a.json()["total"] == 1

                det_a = await api.get(
                    f"/api/v1/documents/{doc_id}", headers=headers_a
                )
                assert det_a.status_code == 200
                assert det_a.json()["chunk_count"] == 1

                # Signed download URL actually downloads the exact uploaded PDF
                dl_resp = await api.get(
                    f"/api/v1/documents/{doc_id}/download", headers=headers_a
                )
                assert dl_resp.status_code == 200
                signed_url = dl_resp.json()["signed_url"]
                fetched = await http.get(signed_url)
                assert fetched.status_code == 200
                assert fetched.content == pdf_bytes

                # Honest AI unconfigured response when GEMINI_API_KEY is not set
                if not settings.is_ai_configured:
                    ai_resp = await api.post(
                        f"/api/v1/documents/{doc_id}/analyze",
                        headers=headers_a,
                        json={"analysis_type": "summary", "force": False},
                    )
                    assert ai_resp.status_code == 503
                    assert ai_resp.json()["error"]["code"] == "ai_not_configured"

                # Cross-user RLS isolation for User B
                assert (
                    await api.get(
                        f"/api/v1/cases/{case_a_id}/documents", headers=headers_b
                    )
                ).status_code == 404
                assert (
                    await api.get(f"/api/v1/documents/{doc_id}", headers=headers_b)
                ).status_code == 404
                assert (
                    await api.get(
                        f"/api/v1/documents/{doc_id}/download", headers=headers_b
                    )
                ).status_code == 404
                assert (
                    await api.post(
                        f"/api/v1/documents/{doc_id}/analyze", headers=headers_b
                    )
                ).status_code == 404
                assert (
                    await api.delete(f"/api/v1/documents/{doc_id}", headers=headers_b)
                ).status_code == 404

                # Delete by User A removes BOTH DB row and Storage blob
                del_resp = await api.delete(
                    f"/api/v1/documents/{doc_id}", headers=headers_a
                )
                assert del_resp.status_code == 204
                async with db.system_transaction() as conn:
                    doc_left = await conn.fetchval(
                        "SELECT count(*) FROM public.case_documents WHERE id = $1",
                        UUID(doc_id),
                    )
                    obj_left = await conn.fetchval(
                        "SELECT count(*) FROM storage.objects WHERE bucket_id = 'case-documents' AND name = $1",
                        storage_path,
                    )
                    assert doc_left == 0
                    assert obj_left == 0
                storage_objects.clear()
        finally:
            await app.state.jwt_verifier.aclose()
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
