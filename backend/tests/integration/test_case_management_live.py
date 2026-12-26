"""Live Phase 3 Case Management integration test against Supabase Auth + RLS."""

from __future__ import annotations

import secrets
from uuid import UUID

import httpx
import pytest

from app.config.settings import get_settings
from app.database.connection import DatabaseManager
from app.main import create_app
from tests.integration.conftest import _cleanup_world

pytestmark = pytest.mark.integration


async def test_live_case_and_client_crud_with_rls_isolation() -> None:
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

    async with httpx.AsyncClient(timeout=20.0) as http:
        try:
            async def _create_and_login(tag: str) -> tuple[UUID, str]:
                email = f"cdcase-{nonce}-{tag}@example.com"
                password = f"Case!{secrets.token_urlsafe(16)}"
                create_resp = await http.post(
                    f"{base_url}/auth/v1/admin/users",
                    headers={"apikey": secret_key, "Content-Type": "application/json"},
                    json={
                        "email": email,
                        "password": password,
                        "email_confirm": True,
                        "user_metadata": {"full_name": f"Lawyer {tag}"},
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

                # Create standalone client for User A
                c_resp = await api.post(
                    "/api/v1/clients",
                    headers=headers_a,
                    json={
                        "client_type": "organization",
                        "full_name": "Indus Logistics Ltd",
                        "email": "legal@indus.example",
                    },
                )
                assert c_resp.status_code == 201
                client_a_id = c_resp.json()["id"]

                # Create case with inline new client atomically
                case_resp = await api.post(
                    "/api/v1/cases",
                    headers=headers_a,
                    json={
                        "title": "Khan v. Capital Authority",
                        "case_number": f"CA-{nonce}",
                        "case_type": "civil",
                        "court_name": "Islamabad High Court",
                        "priority": "high",
                        "filing_date": "2026-12-15",
                        "new_client": {
                            "client_type": "individual",
                            "full_name": "Tariq Khan",
                            "phone": "03001112233",
                        },
                    },
                )
                assert case_resp.status_code == 201
                detail = case_resp.json()
                case_a_id = detail["id"]
                assert detail["primary_client"]["full_name"] == "Tariq Khan"
                assert len(detail["parties"]) == 1
                assert detail["parties"][0]["party_role"] == "client"
                assert len(detail["events"]) == 1
                assert detail["events"][0]["event_type"] == "filing"

                # Duplicate case_number in same workspace returns 409 Conflict
                dup_resp = await api.post(
                    "/api/v1/cases",
                    headers=headers_a,
                    json={"title": "Dup Case", "case_number": f"CA-{nonce}"},
                )
                assert dup_resp.status_code == 409

                # Search & status filter
                list_open = await api.get(
                    f"/api/v1/cases?search=Khan&status=open", headers=headers_a
                )
                assert list_open.status_code == 200
                assert list_open.json()["total"] == 1

                list_closed = await api.get(
                    "/api/v1/cases?status=closed", headers=headers_a
                )
                assert list_closed.status_code == 200
                assert list_closed.json()["total"] == 0

                # Update status -> automatically appends status_change timeline event
                upd = await api.patch(
                    f"/api/v1/cases/{case_a_id}",
                    headers=headers_a,
                    json={"status": "pending", "judge_name": "Justice A. Malik"},
                )
                assert upd.status_code == 200
                assert upd.json()["status"] == "pending"

                # Add party & event manually
                p_resp = await api.post(
                    f"/api/v1/cases/{case_a_id}/parties",
                    headers=headers_a,
                    json={
                        "party_role": "opposing_counsel",
                        "full_name": "Advocate Bilal",
                    },
                )
                assert p_resp.status_code == 201
                party_id = p_resp.json()["id"]

                e_resp = await api.post(
                    f"/api/v1/cases/{case_a_id}/events",
                    headers=headers_a,
                    json={
                        "event_type": "order",
                        "title": "Notice issued to respondent",
                    },
                )
                assert e_resp.status_code == 201

                full_det = await api.get(
                    f"/api/v1/cases/{case_a_id}", headers=headers_a
                )
                assert full_det.status_code == 200
                assert len(full_det.json()["parties"]) == 2
                assert len(full_det.json()["events"]) == 3

                # Cross-user RLS isolation: User B sees zero cases/clients and gets 404/400
                assert (await api.get("/api/v1/cases", headers=headers_b)).json()["total"] == 0
                assert (await api.get("/api/v1/clients", headers=headers_b)).json()["total"] == 0
                assert (await api.get(f"/api/v1/cases/{case_a_id}", headers=headers_b)).status_code == 404
                assert (await api.get(f"/api/v1/clients/{client_a_id}", headers=headers_b)).status_code == 404
                assert (
                    await api.patch(
                        f"/api/v1/cases/{case_a_id}",
                        headers=headers_b,
                        json={"title": "Hijacked"},
                    )
                ).status_code == 404
                assert (
                    await api.delete(f"/api/v1/cases/{case_a_id}", headers=headers_b)
                ).status_code == 404
                assert (
                    await api.post(
                        "/api/v1/cases",
                        headers=headers_b,
                        json={"title": "Cross Link", "primary_client_id": client_a_id},
                    )
                ).status_code == 400

                # Delete party, case, and clients cleanly
                assert (
                    await api.delete(
                        f"/api/v1/cases/{case_a_id}/parties/{party_id}",
                        headers=headers_a,
                    )
                ).status_code == 204
                assert (
                    await api.delete(f"/api/v1/cases/{case_a_id}", headers=headers_a)
                ).status_code == 204
                assert (
                    await api.delete(f"/api/v1/clients/{client_a_id}", headers=headers_a)
                ).status_code == 204
        finally:
            await app.state.jwt_verifier.aclose()
            await _cleanup_world(
                db,
                http,
                settings,
                firm_ids=firm_ids,
                user_ids=user_ids,
                storage_objects=[],
                global_source_ids=[],
            )
            await db.disconnect()
