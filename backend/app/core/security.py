from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import httpx
import jwt
from fastapi import status
from jwt import PyJWK

from app.config.settings import Settings
from app.core.exceptions import AppException

logger = logging.getLogger("casediary.security")

# Module-private sentinel preventing direct construction of VerifiedJwtClaims
# outside `SupabaseJwtVerifier.verify_token`.
_VERIFIED_SENTINEL = object()

_CLOCK_SKEW_LEEWAY_SECONDS = 5
_AUTH_ROLE = "authenticated"


@dataclass(frozen=True)
class VerifiedJwtClaims:
    """Immutable identity claims emitted solely by cryptographic JWT verification."""

    sub: UUID
    email: str | None
    email_verified: bool
    role: str
    issuer: str
    audience: str
    expires_at: int
    user_metadata: dict[str, Any] = field(default_factory=dict)
    _sentinel: object = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._sentinel is not _VERIFIED_SENTINEL:
            raise PermissionError(
                "VerifiedJwtClaims can only be constructed by SupabaseJwtVerifier."
            )

    def to_pg_claims_json(self) -> str:
        """Return minimal JSON payload injected into PostgreSQL `request.jwt.claims`."""
        payload: dict[str, Any] = {
            "sub": str(self.sub),
            "role": _AUTH_ROLE,
            "aud": self.audience,
        }
        if self.email:
            payload["email"] = self.email
        payload["email_verified"] = self.email_verified
        return json.dumps(payload, separators=(",", ":"))


@dataclass(frozen=True)
class _TrustedSigningKey:
    kid: str
    algorithm: str
    key: Any


JwksFetcher = Callable[[], Awaitable[dict[str, Any]]]


def _derive_trusted_key_algorithm(
    jwk_dict: dict[str, Any], allowed_algorithms: frozenset[str]
) -> str | None:
    """Match a JWK strictly against the server's configured algorithm allowlist."""
    use = jwk_dict.get("use")
    if use is not None and use != "sig":
        return None

    kty = jwk_dict.get("kty")
    declared_alg = jwk_dict.get("alg")
    crv = jwk_dict.get("crv")

    if isinstance(declared_alg, str):
        alg = declared_alg.strip().upper()
        if alg not in allowed_algorithms:
            return None
        if alg == "ES256" and not (kty == "EC" and crv == "P-256"):
            return None
        if alg == "ES384" and not (kty == "EC" and crv == "P-384"):
            return None
        if alg == "ES512" and not (kty == "EC" and crv == "P-521"):
            return None
        if alg.startswith("RS") and kty != "RSA":
            return None
        return alg

    # If JWK omits `alg`, infer only from concrete key material AND only if allowed.
    if kty == "EC" and crv == "P-256" and "ES256" in allowed_algorithms:
        return "ES256"
    if kty == "EC" and crv == "P-384" and "ES384" in allowed_algorithms:
        return "ES384"
    if kty == "EC" and crv == "P-521" and "ES512" in allowed_algorithms:
        return "ES512"
    return None


class SupabaseJwtVerifier:
    """Verifies Supabase Auth JWTs against cached public JWKS keys.

    Enforces server-configured asymmetric algorithms (default: `ES256` only),
    never trusting the JWT header's `alg` claim as the source of allowed algorithms.
    Handles key rotation safely with rate-limited unknown-`kid` refresh.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        jwks_fetcher: JwksFetcher | None = None,
    ) -> None:
        self._settings = settings
        self._allowed_algorithms = frozenset(settings.allowed_jwt_algorithms)
        self._expected_issuer = settings.effective_supabase_jwt_issuer
        self._expected_audience = settings.supabase_jwt_audience
        self._jwks_url = settings.effective_supabase_jwks_url
        self._cache_seconds = settings.supabase_jwks_cache_seconds
        self._refresh_cooldown = settings.supabase_jwks_refresh_cooldown_seconds
        self._timeout_seconds = settings.supabase_jwks_timeout_seconds
        self._external_fetcher = jwks_fetcher
        self._http_client: httpx.AsyncClient | None = None

        self._lock = asyncio.Lock()
        self._keys_by_kid: dict[str, _TrustedSigningKey] = {}
        self._last_fetched_monotonic: float | None = None
        self._last_refresh_attempt_monotonic: float | None = None

    async def aclose(self) -> None:
        if self._http_client is not None:
            await self._http_client.aclose()
            self._http_client = None

    async def _fetch_jwks(self) -> dict[str, Any]:
        if self._external_fetcher is not None:
            return await self._external_fetcher()

        if not self._jwks_url:
            raise AppException(
                "Authentication provider JWKS URL is not configured.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="auth_not_configured",
            )

        if self._http_client is None:
            self._http_client = httpx.AsyncClient(timeout=self._timeout_seconds)

        try:
            response = await self._http_client.get(self._jwks_url)
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            logger.warning(
                "jwks_fetch_failed",
                extra={"error_type": type(exc).__name__},
            )
            raise AppException(
                "Unable to retrieve authentication signing keys.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="auth_service_unavailable",
            ) from exc

        if not isinstance(payload, dict) or not isinstance(payload.get("keys"), list):
            raise AppException(
                "Authentication signing keys response is invalid.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="auth_service_unavailable",
            )
        return payload

    def _parse_jwks(self, jwks_payload: dict[str, Any]) -> dict[str, _TrustedSigningKey]:
        parsed: dict[str, _TrustedSigningKey] = {}
        for raw_jwk in jwks_payload.get("keys", []):
            if not isinstance(raw_jwk, dict):
                continue
            kid = raw_jwk.get("kid")
            if not isinstance(kid, str) or not kid.strip():
                continue
            trusted_alg = _derive_trusted_key_algorithm(raw_jwk, self._allowed_algorithms)
            if trusted_alg is None:
                continue
            try:
                signing_key = PyJWK.from_dict(raw_jwk, algorithm=trusted_alg).key
            except Exception:
                continue
            parsed[kid] = _TrustedSigningKey(kid=kid, algorithm=trusted_alg, key=signing_key)
        return parsed

    def _is_cache_fresh(self, now: float) -> bool:
        if self._last_fetched_monotonic is None or not self._keys_by_kid:
            return False
        return (now - self._last_fetched_monotonic) < self._cache_seconds

    async def _resolve_signing_key(self, kid: str) -> _TrustedSigningKey:
        now = time.monotonic()

        # Fast path: fresh cache contains requested kid.
        if self._is_cache_fresh(now) and kid in self._keys_by_kid:
            return self._keys_by_kid[kid]

        async with self._lock:
            now = time.monotonic()
            if self._is_cache_fresh(now) and kid in self._keys_by_kid:
                return self._keys_by_kid[kid]

            needs_refresh = (not self._is_cache_fresh(now)) or (kid not in self._keys_by_kid)
            if needs_refresh:
                can_attempt = (
                    self._last_refresh_attempt_monotonic is None
                    or (now - self._last_refresh_attempt_monotonic) >= self._refresh_cooldown
                    or not self._keys_by_kid
                )
                if can_attempt:
                    self._last_refresh_attempt_monotonic = now
                    try:
                        payload = await self._fetch_jwks()
                    except AppException:
                        # Fail closed unless we still have a usable matching key in cache.
                        if kid in self._keys_by_kid:
                            return self._keys_by_kid[kid]
                        raise
                    parsed = self._parse_jwks(payload)
                    self._keys_by_kid = parsed
                    self._last_fetched_monotonic = time.monotonic()

            trusted_key = self._keys_by_kid.get(kid)
            if trusted_key is None:
                raise AppException(
                    "Invalid authentication token signing key.",
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    code="invalid_token_kid",
                )
            return trusted_key

    async def verify_token(self, token: str) -> VerifiedJwtClaims:
        """Cryptographically verify a Supabase access JWT and return sealed claims."""
        if not token or len(token) > 8192:
            raise AppException(
                "Invalid authentication token.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="invalid_token",
            )

        if not self._expected_issuer:
            raise AppException(
                "Authentication issuer is not configured.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="auth_not_configured",
            )

        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise AppException(
                "Malformed authentication token.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="malformed_token",
            ) from exc

        kid = header.get("kid")
        if not isinstance(kid, str) or not kid.strip():
            raise AppException(
                "Authentication token is missing a valid key identifier.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="invalid_token_kid",
            )

        # Reject disallowed header algorithms immediately against server allowlist.
        header_alg = header.get("alg")
        if not isinstance(header_alg, str) or header_alg.upper() not in self._allowed_algorithms:
            raise AppException(
                "Unsupported authentication token algorithm.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="invalid_token_algorithm",
            )

        signing_key = await self._resolve_signing_key(kid)

        # Always verify strictly with the trusted JWKS key's server-validated algorithm.
        try:
            decoded = jwt.decode(
                token,
                signing_key.key,
                algorithms=[signing_key.algorithm],
                issuer=self._expected_issuer,
                audience=self._expected_audience,
                leeway=_CLOCK_SKEW_LEEWAY_SECONDS,
                options={
                    "require": ["exp", "sub", "iss", "aud"],
                    "verify_signature": True,
                    "verify_exp": True,
                    "verify_iss": True,
                    "verify_aud": True,
                },
            )
        except jwt.ExpiredSignatureError as exc:
            raise AppException(
                "Authentication token has expired.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="token_expired",
            ) from exc
        except jwt.InvalidIssuerError as exc:
            raise AppException(
                "Authentication token issuer is invalid.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="invalid_token_issuer",
            ) from exc
        except jwt.InvalidAudienceError as exc:
            raise AppException(
                "Authentication token audience is invalid.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="invalid_token_audience",
            ) from exc
        except jwt.PyJWTError as exc:
            raise AppException(
                "Authentication token verification failed.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="invalid_token",
            ) from exc

        raw_sub = decoded.get("sub")
        if not isinstance(raw_sub, str):
            raise AppException(
                "Authentication token subject is missing.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="invalid_token_subject",
            )
        try:
            sub = UUID(raw_sub)
        except ValueError as exc:
            raise AppException(
                "Authentication token subject is invalid.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="invalid_token_subject",
            ) from exc

        role = decoded.get("role")
        if role != _AUTH_ROLE:
            raise AppException(
                "Authentication token role is not authorized.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="invalid_token_role",
            )

        raw_email = decoded.get("email")
        email = raw_email.strip().lower() if isinstance(raw_email, str) and raw_email.strip() else None

        raw_metadata = decoded.get("user_metadata")
        user_metadata = raw_metadata if isinstance(raw_metadata, dict) else {}
        email_verified = bool(
            decoded.get("email_verified")
            or user_metadata.get("email_verified")
            or False
        )

        raw_aud = decoded.get("aud")
        audience = raw_aud if isinstance(raw_aud, str) else self._expected_audience

        return VerifiedJwtClaims(
            sub=sub,
            email=email,
            email_verified=email_verified,
            role=_AUTH_ROLE,
            issuer=str(decoded["iss"]),
            audience=audience,
            expires_at=int(decoded["exp"]),
            user_metadata=dict(user_metadata),
            _sentinel=_VERIFIED_SENTINEL,
        )
