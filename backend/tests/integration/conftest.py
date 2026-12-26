"""Shared fixtures for live Phase 2B Supabase integration tests.

Requires RUN_DB_INTEGRATION_TESTS=true and configured backend/.env credentials.
Creates 6 ephemeral users via Supabase Auth Admin API (using sb_secret_/service key
in the `apikey` header) and deletes all test rows, blobs, and users on teardown.
"""

from __future__ import annotations

import json
import os
import secrets
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

from app.config.settings import Settings, get_settings
from app.core.security import SupabaseJwtVerifier, VerifiedJwtClaims
from app.database.connection import DatabaseManager
from app.services.onboarding_service import OnboardingService


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if os.getenv("RUN_DB_INTEGRATION_TESTS", "").lower() == "true":
        return
    skip_marker = pytest.mark.skip(
        reason="Set RUN_DB_INTEGRATION_TESTS=true to run live Supabase integration tests."
    )
    for item in items:
        if "integration" in item.keywords:
            item.add_marker(skip_marker)


@dataclass(frozen=True)
class SeededUser:
    id: UUID
    email: str
    full_name: str
    personal_firm_id: UUID
    claims: VerifiedJwtClaims


@dataclass
class Phase2BWorld:
    db: DatabaseManager
    settings: Settings
    nonce: str
    solo_a: SeededUser
    firm_b_owner: SeededUser
    firm_b_admin: SeededUser
    firm_b_lawyer: SeededUser
    firm_b_viewer: SeededUser
    firm_c_owner: SeededUser
    firm_b_id: UUID
    firm_c_id: UUID
    all_user_ids: list[UUID]
    all_firm_ids: list[UUID]
    created_storage_objects: list[tuple[str, str]]
    created_global_source_ids: list[UUID]


def _supabase_admin_headers(settings: Settings) -> dict[str, str]:
    secret_key = settings.supabase_service_role_key.get_secret_value()
    return {
        "apikey": secret_key,
        "Content-Type": "application/json",
    }


async def _create_auth_user(
    http: httpx.AsyncClient,
    settings: Settings,
    *,
    email: str,
    full_name: str,
) -> UUID:
    password = f"Test!{secrets.token_urlsafe(18)}"
    resp = await http.post(
        f"{settings.supabase_url.rstrip('/')}/auth/v1/admin/users",
        headers=_supabase_admin_headers(settings),
        json={
            "email": email,
            "password": password,
            "email_confirm": True,
            "user_metadata": {"full_name": full_name},
        },
    )
    if resp.status_code not in (200, 201):
        raise RuntimeError(
            f"Failed to create ephemeral test user (HTTP {resp.status_code})."
        )
    return UUID(resp.json()["id"])


async def _delete_auth_user(
    http: httpx.AsyncClient,
    settings: Settings,
    user_id: UUID,
) -> None:
    await http.delete(
        f"{settings.supabase_url.rstrip('/')}/auth/v1/admin/users/{user_id}",
        headers=_supabase_admin_headers(settings),
    )


async def _delete_storage_object(
    http: httpx.AsyncClient,
    settings: Settings,
    bucket: str,
    path: str,
) -> None:
    resp = await http.request(
        "DELETE",
        f"{settings.supabase_url.rstrip('/')}/storage/v1/object/{bucket}",
        headers=_supabase_admin_headers(settings),
        json={"prefixes": [path]},
    )
    if resp.status_code not in (200, 204):
        raise RuntimeError(f"Failed to delete test Storage object (HTTP {resp.status_code}).")


async def _cleanup_world(
    db: DatabaseManager,
    http: httpx.AsyncClient,
    settings: Settings,
    *,
    firm_ids: list[UUID],
    user_ids: list[UUID],
    storage_objects: list[tuple[str, str]],
    global_source_ids: list[UUID],
) -> None:
    for bucket, path in reversed(storage_objects):
        try:
            await _delete_storage_object(http, settings, bucket, path)
        except Exception:
            pass

    if firm_ids or user_ids or global_source_ids:
        async with db.system_transaction() as conn:
            if firm_ids:
                # Clear RESTRICT-protected child tables before deleting firms.
                await conn.execute("DELETE FROM public.usage_records WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.generated_reports WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.notifications WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.citations WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.extracted_entities WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.document_analyses WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.agent_execution_logs WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.agent_approvals WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.agent_tool_calls WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.agent_steps WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.agent_runs WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.legal_research_results WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.legal_research_sessions WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.document_chunks WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.case_documents WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.legal_document_chunks WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.legal_documents WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.legal_sources WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.reminders WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.tasks WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.hearings WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.case_events WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.case_parties WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.cases WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.clients WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.subscriptions WHERE firm_id = ANY($1::uuid[])", firm_ids)
                await conn.execute("DELETE FROM public.firm_memberships WHERE firm_id = ANY($1::uuid[])", firm_ids)
                if user_ids:
                    await conn.execute(
                        "UPDATE public.profiles SET default_firm_id = NULL WHERE id = ANY($1::uuid[])",
                        user_ids,
                    )
                await conn.execute("DELETE FROM public.law_firms WHERE id = ANY($1::uuid[])", firm_ids)

            if global_source_ids:
                await conn.execute(
                    "DELETE FROM public.legal_documents WHERE source_id = ANY($1::uuid[])",
                    global_source_ids,
                )
                await conn.execute(
                    "DELETE FROM public.legal_sources WHERE id = ANY($1::uuid[])",
                    global_source_ids,
                )

            if user_ids:
                await conn.execute("DELETE FROM public.profiles WHERE id = ANY($1::uuid[])", user_ids)

    for uid in user_ids:
        try:
            await _delete_auth_user(http, settings, uid)
        except Exception:
            pass


@pytest.fixture
async def world() -> AsyncIterator[Phase2BWorld]:
    settings = get_settings()
    if not (settings.is_database_configured and settings.is_supabase_admin_configured):
        pytest.skip("DATABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required.")

    # Use a single-connection pool to prove zero role/claim leak across pooled reuse!
    pool_settings = settings.model_copy(
        update={
            "db_pool_min_size": 1,
            "db_pool_max_size": 1,
            "db_connect_timeout_seconds": 10.0,
            "db_command_timeout_seconds": 30.0,
        }
    )
    db = DatabaseManager(settings=pool_settings)
    await db.connect()
    onboarding = OnboardingService(db)
    nonce = secrets.token_hex(4)
    user_ids: list[UUID] = []
    firm_ids: list[UUID] = []
    storage_objects: list[tuple[str, str]] = []
    global_source_ids: list[UUID] = []

    async with httpx.AsyncClient(timeout=20.0) as http:
        try:
            specs = [
                ("solo_a", "Solo Lawyer A"),
                ("firm_b_owner", "Firm B Owner"),
                ("firm_b_admin", "Firm B Admin"),
                ("firm_b_lawyer", "Firm B Lawyer"),
                ("firm_b_viewer", "Firm B Viewer"),
                ("firm_c_owner", "Firm C Owner"),
            ]
            # Mint real ES256 test JWTs verified through SupabaseJwtVerifier (no production backdoor).
            test_ec_key = ec.generate_private_key(ec.SECP256R1())
            test_jwk = json.loads(ECAlgorithm.to_jwk(test_ec_key.public_key()))
            test_jwk.update({"kid": "integration-test-kid", "use": "sig", "alg": "ES256"})
            test_issuer = settings.effective_supabase_jwt_issuer or "https://test.supabase.co/auth/v1"

            async def _test_jwks_fetcher() -> dict[str, Any]:
                return {"keys": [test_jwk]}

            test_verifier = SupabaseJwtVerifier(
                settings.model_copy(
                    update={
                        "supabase_jwt_issuer": test_issuer,
                        "supabase_jwt_algorithms": "ES256",
                    }
                ),
                jwks_fetcher=_test_jwks_fetcher,
            )

            users: dict[str, SeededUser] = {}
            for key, full_name in specs:
                email = f"cdtest-{nonce}-{key}@example.com"
                uid = await _create_auth_user(http, settings, email=email, full_name=full_name)
                user_ids.append(uid)
                boot = await onboarding.bootstrap_user_workspace(
                    user_id=uid, email=email, full_name=full_name
                )
                firm_ids.append(boot.personal_firm_id)
                now = int(time.time())
                signed_jwt = jwt.encode(
                    {
                        "iss": test_issuer,
                        "aud": settings.supabase_jwt_audience,
                        "role": "authenticated",
                        "sub": str(uid),
                        "email": email,
                        "email_verified": True,
                        "iat": now,
                        "exp": now + 3600,
                    },
                    test_ec_key,
                    algorithm="ES256",
                    headers={"kid": "integration-test-kid"},
                )
                verified_claims = await test_verifier.verify_token(signed_jwt)
                users[key] = SeededUser(
                    id=uid,
                    email=email,
                    full_name=full_name,
                    personal_firm_id=boot.personal_firm_id,
                    claims=verified_claims,
                )

            async with db.system_transaction() as conn:
                firm_b_id = await conn.fetchval(
                    """
                    INSERT INTO public.law_firms (name, slug, workspace_type, owner_user_id)
                    VALUES ($1, $2, 'firm', $3)
                    RETURNING id
                    """,
                    f"Firm B {nonce}",
                    f"firm-b-{nonce}",
                    users["firm_b_owner"].id,
                )
                firm_c_id = await conn.fetchval(
                    """
                    INSERT INTO public.law_firms (name, slug, workspace_type, owner_user_id)
                    VALUES ($1, $2, 'firm', $3)
                    RETURNING id
                    """,
                    f"Firm C {nonce}",
                    f"firm-c-{nonce}",
                    users["firm_c_owner"].id,
                )
                firm_ids.extend([firm_b_id, firm_c_id])

                for u, role in [
                    (users["firm_b_owner"], "owner"),
                    (users["firm_b_admin"], "admin"),
                    (users["firm_b_lawyer"], "lawyer"),
                    (users["firm_b_viewer"], "viewer"),
                ]:
                    await conn.execute(
                        """
                        INSERT INTO public.firm_memberships (firm_id, user_id, role, status, joined_at)
                        VALUES ($1, $2, $3, 'active', now())
                        """,
                        firm_b_id,
                        u.id,
                        role,
                    )
                await conn.execute(
                    """
                    INSERT INTO public.firm_memberships (firm_id, user_id, role, status, joined_at)
                    VALUES ($1, $2, 'owner', 'active', now())
                    """,
                    firm_c_id,
                    users["firm_c_owner"].id,
                )
                for fid in (firm_b_id, firm_c_id):
                    await conn.execute(
                        """
                        INSERT INTO public.subscriptions (firm_id, plan_code, status)
                        VALUES ($1, 'firm', 'active')
                        """,
                        fid,
                    )

            yield Phase2BWorld(
                db=db,
                settings=settings,
                nonce=nonce,
                solo_a=users["solo_a"],
                firm_b_owner=users["firm_b_owner"],
                firm_b_admin=users["firm_b_admin"],
                firm_b_lawyer=users["firm_b_lawyer"],
                firm_b_viewer=users["firm_b_viewer"],
                firm_c_owner=users["firm_c_owner"],
                firm_b_id=firm_b_id,
                firm_c_id=firm_c_id,
                all_user_ids=user_ids,
                all_firm_ids=firm_ids,
                created_storage_objects=storage_objects,
                created_global_source_ids=global_source_ids,
            )
        finally:
            await _cleanup_world(
                db,
                http,
                settings,
                firm_ids=firm_ids,
                user_ids=user_ids,
                storage_objects=storage_objects,
                global_source_ids=global_source_ids,
            )
            await db.disconnect()
