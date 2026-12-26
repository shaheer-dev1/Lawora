from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID, uuid4

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from jwt.algorithms import ECAlgorithm, RSAAlgorithm

from app.api.deps import get_jwt_verifier, get_onboarding_service
from app.config.settings import Settings
from app.core.exceptions import AppException
from app.core.security import SupabaseJwtVerifier, VerifiedJwtClaims
from app.database.connection import DatabaseManager
from app.main import create_app
from app.repositories.workspace_repository import BootstrapWorkspaceResult

ISSUER = "https://example.supabase.co/auth/v1"
AUDIENCE = "authenticated"


def _make_ec_keypair(kid: str) -> tuple[ec.EllipticCurvePrivateKey, dict[str, Any]]:
    priv = ec.generate_private_key(ec.SECP256R1())
    jwk = json.loads(ECAlgorithm.to_jwk(priv.public_key()))
    jwk.update({"kid": kid, "use": "sig", "alg": "ES256"})
    return priv, jwk


def _make_rsa_keypair(kid: str) -> tuple[rsa.RSAPrivateKey, dict[str, Any]]:
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(RSAAlgorithm.to_jwk(priv.public_key()))
    jwk.update({"kid": kid, "use": "sig", "alg": "RS256"})
    return priv, jwk


def _sign_es256(
    priv: ec.EllipticCurvePrivateKey,
    *,
    kid: str,
    sub: str | None = None,
    email: str | None = "lawyer@example.com",
    role: str = "authenticated",
    iss: str = ISSUER,
    aud: str = AUDIENCE,
    exp_offset: int = 3600,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    now = int(time.time())
    payload: dict[str, Any] = {
        "iss": iss,
        "aud": aud,
        "role": role,
        "iat": now,
        "exp": now + exp_offset,
    }
    if sub is not None:
        payload["sub"] = sub
    if email is not None:
        payload["email"] = email
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, priv, algorithm="ES256", headers={"kid": kid})


def _auth_settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "app_env": "test",
        "supabase_url": "https://example.supabase.co",
        "supabase_jwt_audience": AUDIENCE,
        "supabase_jwt_algorithms": "ES256",
        "supabase_jwks_refresh_cooldown_seconds": 0.0,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_verified_jwt_claims_cannot_be_constructed_directly() -> None:
    with pytest.raises(PermissionError):
        VerifiedJwtClaims(
            sub=uuid4(),
            email="attacker@example.com",
            email_verified=True,
            role="authenticated",
            issuer=ISSUER,
            audience=AUDIENCE,
            expires_at=int(time.time()) + 3600,
        )


def test_settings_rejects_hs256_and_none_in_jwt_algorithms() -> None:
    for bad_alg in ("HS256", "none", "ES256,HS256"):
        settings = _auth_settings(supabase_jwt_algorithms=bad_alg)
        with pytest.raises(ValueError):
            _ = settings.allowed_jwt_algorithms


async def test_verifier_accepts_valid_es256_and_rotates_on_unknown_kid() -> None:
    priv1, jwk1 = _make_ec_keypair("kid-1")
    priv2, jwk2 = _make_ec_keypair("kid-2")
    active_keys = [jwk1]
    fetch_count = 0

    async def fetcher() -> dict[str, Any]:
        nonlocal fetch_count
        fetch_count += 1
        return {"keys": list(active_keys)}

    verifier = SupabaseJwtVerifier(_auth_settings(), jwks_fetcher=fetcher)
    uid = str(uuid4())
    tok1 = _sign_es256(priv1, kid="kid-1", sub=uid, email="Alice@Example.COM")
    claims1 = await verifier.verify_token(tok1)
    assert str(claims1.sub) == uid
    assert claims1.email == "alice@example.com"
    assert claims1.role == "authenticated"
    assert fetch_count == 1

    # Rotate key in JWKS; verifier refreshes on unknown kid-2 and succeeds.
    active_keys = [jwk1, jwk2]
    tok2 = _sign_es256(priv2, kid="kid-2", sub=uid)
    claims2 = await verifier.verify_token(tok2)
    assert str(claims2.sub) == uid
    assert fetch_count == 2


async def test_verifier_respects_unknown_kid_refresh_cooldown() -> None:
    priv1, jwk1 = _make_ec_keypair("kid-1")
    fetch_count = 0

    async def fetcher() -> dict[str, Any]:
        nonlocal fetch_count
        fetch_count += 1
        return {"keys": [jwk1]}

    verifier = SupabaseJwtVerifier(
        _auth_settings(supabase_jwks_refresh_cooldown_seconds=60.0),
        jwks_fetcher=fetcher,
    )
    valid_tok = _sign_es256(priv1, kid="kid-1", sub=str(uuid4()))
    await verifier.verify_token(valid_tok)
    assert fetch_count == 1

    for _ in range(3):
        bad_kid_tok = _sign_es256(priv1, kid="unknown-spam-kid", sub=str(uuid4()))
        with pytest.raises(AppException) as exc:
            await verifier.verify_token(bad_kid_tok)
        assert exc.value.status_code == 401
        assert exc.value.code == "invalid_token_kid"
    assert fetch_count == 1


@pytest.mark.parametrize(
    "case,expected_code",
    [
        ("expired", "token_expired"),
        ("wrong_sig", "invalid_token"),
        ("wrong_issuer", "invalid_token_issuer"),
        ("wrong_audience", "invalid_token_audience"),
        ("missing_sub", "invalid_token"),
        ("bad_sub", "invalid_token_subject"),
        ("wrong_role", "invalid_token_role"),
        ("rs256_disallowed", "invalid_token_algorithm"),
        ("hs256_disallowed", "invalid_token_algorithm"),
        ("alg_none", "invalid_token_algorithm"),
        ("malformed", "malformed_token"),
    ],
)
async def test_verifier_rejects_invalid_tokens(case: str, expected_code: str) -> None:
    priv, jwk = _make_ec_keypair("kid-1")
    wrong_priv, _ = _make_ec_keypair("kid-1")
    rsa_priv, rsa_jwk = _make_rsa_keypair("kid-rsa")

    async def fetcher() -> dict[str, Any]:
        return {"keys": [jwk, rsa_jwk]}

    verifier = SupabaseJwtVerifier(_auth_settings(), jwks_fetcher=fetcher)
    uid = str(uuid4())

    if case == "expired":
        token = _sign_es256(priv, kid="kid-1", sub=uid, exp_offset=-120)
    elif case == "wrong_sig":
        token = _sign_es256(wrong_priv, kid="kid-1", sub=uid)
    elif case == "wrong_issuer":
        token = _sign_es256(priv, kid="kid-1", sub=uid, iss="https://evil.example/auth/v1")
    elif case == "wrong_audience":
        token = _sign_es256(priv, kid="kid-1", sub=uid, aud="anon")
    elif case == "missing_sub":
        token = _sign_es256(priv, kid="kid-1", sub=None)
    elif case == "bad_sub":
        token = _sign_es256(priv, kid="kid-1", sub="not-a-uuid")
    elif case == "wrong_role":
        token = _sign_es256(priv, kid="kid-1", sub=uid, role="anon")
    elif case == "rs256_disallowed":
        token = jwt.encode(
            {
                "iss": ISSUER,
                "aud": AUDIENCE,
                "role": "authenticated",
                "sub": uid,
                "exp": int(time.time()) + 3600,
            },
            rsa_priv,
            algorithm="RS256",
            headers={"kid": "kid-rsa"},
        )
    elif case == "hs256_disallowed":
        token = jwt.encode(
            {
                "iss": ISSUER,
                "aud": AUDIENCE,
                "role": "authenticated",
                "sub": uid,
                "exp": int(time.time()) + 3600,
            },
            "shared-secret-attempt-long-enough-123456",
            algorithm="HS256",
            headers={"kid": "kid-1"},
        )
    elif case == "alg_none":
        token = jwt.encode(
            {
                "iss": ISSUER,
                "aud": AUDIENCE,
                "role": "authenticated",
                "sub": uid,
                "exp": int(time.time()) + 3600,
            },
            None,
            algorithm="none",
            headers={"kid": "kid-1"},
        )
    else:
        token = "not.a.valid.jwt"

    with pytest.raises(AppException) as exc:
        await verifier.verify_token(token)
    assert exc.value.status_code == 401
    assert exc.value.code == expected_code


async def test_user_transaction_rejects_unverified_dict() -> None:
    db = DatabaseManager(_auth_settings())
    with pytest.raises(TypeError):
        async with db.user_transaction({"sub": str(uuid4())}):  # type: ignore[arg-type]
            pass


async def test_bootstrap_endpoint_requires_auth_and_forbids_impersonation() -> None:
    priv, jwk = _make_ec_keypair("kid-1")

    async def fetcher() -> dict[str, Any]:
        return {"keys": [jwk]}

    settings = _auth_settings()
    app = create_app(settings=settings)
    verifier = SupabaseJwtVerifier(settings, jwks_fetcher=fetcher)

    calls: list[dict[str, Any]] = []
    firm_id = uuid4()
    membership_id = uuid4()
    subscription_id = uuid4()

    class _FakeOnboarding:
        async def bootstrap_user_workspace(
            self,
            *,
            user_id: UUID,
            email: str,
            full_name: str,
            timezone: str = "Asia/Karachi",
        ) -> BootstrapWorkspaceResult:
            calls.append(
                {
                    "user_id": user_id,
                    "email": email,
                    "full_name": full_name,
                    "timezone": timezone,
                }
            )
            return BootstrapWorkspaceResult(
                user_id=user_id,
                profile_created=len(calls) == 1,
                personal_firm_id=firm_id,
                firm_created=len(calls) == 1,
                membership_id=membership_id,
                subscription_id=subscription_id,
                default_firm_id=firm_id,
            )

    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    app.dependency_overrides[get_onboarding_service] = lambda: _FakeOnboarding()

    real_uid = uuid4()
    token = _sign_es256(priv, kid="kid-1", sub=str(real_uid), email="verified@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        # Unauthenticated requests rejected on protected routes; health remains open.
        assert (await ac.post("/api/v1/workspaces/bootstrap")).status_code == 401
        assert (await ac.get("/api/v1/auth/me")).status_code == 401
        assert (await ac.get("/api/v1/health")).status_code == 200

        # Attempted impersonation fields in body are rejected explicitly.
        imp_resp = await ac.post(
            "/api/v1/workspaces/bootstrap",
            headers=headers,
            json={"user_id": str(uuid4()), "email": "victim@example.com"},
        )
        assert imp_resp.status_code == 422
        assert calls == []

        # Valid authenticated bootstrap uses verified JWT identity and is idempotent.
        r1 = await ac.post(
            "/api/v1/workspaces/bootstrap",
            headers=headers,
            json={"full_name": "Verified Advocate"},
        )
        r2 = await ac.post("/api/v1/workspaces/bootstrap", headers=headers)
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r1.json()["user_id"] == str(real_uid)
        assert r1.json()["profile_created"] is True
        assert r2.json()["profile_created"] is False
        assert calls[0]["user_id"] == real_uid
        assert calls[0]["email"] == "verified@example.com"
        assert calls[1]["user_id"] == real_uid
        assert calls[1]["email"] == "verified@example.com"
