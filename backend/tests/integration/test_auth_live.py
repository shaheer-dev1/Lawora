"""Live Phase 2C end-to-end Supabase Auth + ES256 JWKS + FastAPI RLS test."""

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


async def test_live_supabase_es256_auth_bootstrap_and_isolation() -> None:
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
            async def _provision_and_login(tag: str) -> tuple[UUID, str, str]:
                email = f"cdauth-{nonce}-{tag}@example.com"
                password = f"Auth!{secrets.token_urlsafe(16)}"
                create_resp = await http.post(
                    f"{base_url}/auth/v1/admin/users",
                    headers={"apikey": secret_key, "Content-Type": "application/json"},
                    json={
                        "email": email,
                        "password": password,
                        "email_confirm": True,
                        "user_metadata": {"full_name": f"Auth User {tag}"},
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
                access_token = token_resp.json()["access_token"]
                return uid, email, access_token

            uid_a, email_a, token_a = await _provision_and_login("a")
            uid_b, email_b, token_b = await _provision_and_login("b")

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as api:
                # Diagnostic endpoint remains public with no user/workspace data.
                health_resp = await api.get("/api/v1/health")
                assert health_resp.status_code == 200
                assert "workspaces" not in health_resp.json()

                # Unauthenticated /me and /bootstrap rejected.
                assert (await api.get("/api/v1/auth/me")).status_code == 401
                assert (await api.post("/api/v1/workspaces/bootstrap")).status_code == 401

                headers_a = {"Authorization": f"Bearer {token_a}"}
                headers_b = {"Authorization": f"Bearer {token_b}"}

                # Before bootstrap, real ES256 JWKS verification succeeds & reports onboarding required.
                me_before = await api.get("/api/v1/auth/me", headers=headers_a)
                assert me_before.status_code == 200
                assert me_before.json()["user_id"] == str(uid_a)
                assert me_before.json()["onboarding_required"] is True
                assert me_before.json()["workspaces"] == []

                # Attempted body impersonation rejected with 422.
                imp = await api.post(
                    "/api/v1/workspaces/bootstrap",
                    headers=headers_a,
                    json={"user_id": str(uid_b), "email": email_b},
                )
                assert imp.status_code == 422

                # Idempotent bootstrap for A & B.
                ba1 = await api.post("/api/v1/workspaces/bootstrap", headers=headers_a)
                ba2 = await api.post("/api/v1/workspaces/bootstrap", headers=headers_a)
                bb1 = await api.post("/api/v1/workspaces/bootstrap", headers=headers_b)
                assert ba1.status_code == 200 and ba2.status_code == 200 and bb1.status_code == 200

                firm_a = UUID(ba1.json()["personal_firm_id"])
                firm_b = UUID(bb1.json()["personal_firm_id"])
                firm_ids.extend([firm_a, firm_b])

                assert ba1.json()["firm_created"] is True
                assert ba2.json()["firm_created"] is False
                assert ba2.json()["personal_firm_id"] == str(firm_a)
                assert firm_a != firm_b

                # RLS-backed /me isolates User A from User B completely.
                me_a = await api.get("/api/v1/auth/me", headers=headers_a)
                me_b = await api.get("/api/v1/auth/me", headers=headers_b)
                assert me_a.status_code == 200 and me_b.status_code == 200
                assert me_a.json()["onboarding_required"] is False
                assert me_a.json()["profile"]["email"] == email_a
                assert [w["id"] for w in me_a.json()["workspaces"]] == [str(firm_a)]
                assert me_b.json()["profile"]["email"] == email_b
                assert [w["id"] for w in me_b.json()["workspaces"]] == [str(firm_b)]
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
