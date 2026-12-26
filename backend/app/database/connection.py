import asyncio
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlparse, urlsplit, urlunsplit

import asyncpg

from app.config.settings import Settings
from app.core.security import VerifiedJwtClaims

logger = logging.getLogger("casediary.database")

DatabaseStatus = Literal[
    "connected",
    "not_configured",
    "misconfigured",
    "unavailable",
]

_VALID_POSTGRES_SCHEMES = frozenset({"postgres", "postgresql"})
# Prisma/Supabase URIs sometimes include ?pgbouncer=true, which asyncpg forwards
# into server_settings where PostgreSQL/Supavisor rejects it.
_UNSUPPORTED_ASYNCPG_QUERY_PARAMS = frozenset({"pgbouncer"})


@dataclass(frozen=True)
class DatabaseCheckResult:
    """Result of a database connectivity check."""

    status: DatabaseStatus
    configured: bool
    connected: bool
    driver: str
    message: str
    latency_ms: float | None = None


def _validate_dsn_scheme(dsn: str) -> bool:
    try:
        parsed = urlparse(dsn)
    except ValueError:
        return False
    return parsed.scheme.lower() in _VALID_POSTGRES_SCHEMES and bool(parsed.hostname)


def sanitize_database_dsn(dsn: str) -> tuple[str, list[str]]:
    """Strip query parameters unsupported by asyncpg (e.g. `pgbouncer`).

    Preserves `netloc` verbatim so percent-encoded credentials are untouched.
    """
    parts = urlsplit(dsn)
    if not parts.query:
        return dsn, []

    kept_params: list[tuple[str, str]] = []
    removed_keys: list[str] = []
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        if key.lower() in _UNSUPPORTED_ASYNCPG_QUERY_PARAMS:
            removed_keys.append(key.lower())
        else:
            kept_params.append((key, value))

    if not removed_keys:
        return dsn, []

    sanitized_query = urlencode(kept_params, doseq=True)
    sanitized = urlunsplit(
        (parts.scheme, parts.netloc, parts.path, sanitized_query, parts.fragment)
    )
    return sanitized, sorted(set(removed_keys))


def _classify_connection_error(exc: BaseException) -> str:
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return "Database connection timed out."
    if isinstance(exc, asyncpg.InvalidPasswordError):
        return "Database authentication failed."
    if isinstance(exc, asyncpg.InvalidCatalogNameError):
        return "Configured database name does not exist."
    if isinstance(exc, (asyncpg.PostgresConnectionError, OSError)):
        return "Unable to reach the configured database host."
    if isinstance(exc, (asyncpg.PostgresSyntaxError, asyncpg.PostgresError)):
        return "Database rejected the connectivity check."
    return "Database connection failed."


class DatabaseManager:
    """Manages an optional asynchronous PostgreSQL pool via asyncpg.

    Designed for Supabase PostgreSQL without introducing ORM overhead.
    Supports Supabase Transaction Pooler (PgBouncer) through
    `statement_cache_size=0`.
    """

    DRIVER_NAME = "asyncpg"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._pool: asyncpg.Pool | None = None
        self._lock = asyncio.Lock()

    async def connect(self) -> None:
        """Initialize the connection pool if DATABASE_URL is configured."""
        dsn = self._settings.database_url_value
        if not dsn:
            logger.info(
                "database_not_configured",
                extra={"driver": self.DRIVER_NAME},
            )
            return

        if not _validate_dsn_scheme(dsn):
            logger.warning(
                "database_misconfigured",
                extra={"driver": self.DRIVER_NAME, "reason": "invalid_scheme_or_host"},
            )
            return

        sanitized_dsn, removed_params = sanitize_database_dsn(dsn)
        if removed_params:
            logger.info(
                "database_dsn_sanitized",
                extra={
                    "driver": self.DRIVER_NAME,
                    "removed_params": removed_params,
                },
            )

        async with self._lock:
            if self._pool is not None:
                return
            try:
                self._pool = await asyncpg.create_pool(
                    dsn=sanitized_dsn,
                    min_size=self._settings.db_pool_min_size,
                    max_size=self._settings.db_pool_max_size,
                    timeout=self._settings.db_connect_timeout_seconds,
                    command_timeout=self._settings.db_command_timeout_seconds,
                    statement_cache_size=self._settings.db_statement_cache_size,
                )
            except Exception as exc:
                logger.warning(
                    "database_startup_connect_failed",
                    extra={
                        "driver": self.DRIVER_NAME,
                        "error_type": type(exc).__name__,
                    },
                )
                self._pool = None
            else:
                logger.info(
                    "database_pool_initialized",
                    extra={"driver": self.DRIVER_NAME},
                )

    async def disconnect(self) -> None:
        """Close the active connection pool cleanly."""
        async with self._lock:
            if self._pool is not None:
                await self._pool.close()
                self._pool = None
                logger.info(
                    "database_pool_closed",
                    extra={"driver": self.DRIVER_NAME},
                )

    async def ping(self) -> DatabaseCheckResult:
        """Execute a lightweight `SELECT 1` check and report honest status."""
        dsn = self._settings.database_url_value
        if not dsn:
            return DatabaseCheckResult(
                status="not_configured",
                configured=False,
                connected=False,
                driver=self.DRIVER_NAME,
                message=(
                    "DATABASE_URL is not configured. "
                    "Set it in backend/.env to enable Supabase PostgreSQL connectivity."
                ),
            )

        if not _validate_dsn_scheme(dsn):
            return DatabaseCheckResult(
                status="misconfigured",
                configured=True,
                connected=False,
                driver=self.DRIVER_NAME,
                message=(
                    "DATABASE_URL is invalid. Expected a postgres:// or "
                    "postgresql:// connection string with a valid host."
                ),
            )

        start = time.perf_counter()
        temp_conn: asyncpg.Connection | None = None
        try:
            if self._pool is not None:
                async with self._pool.acquire(
                    timeout=self._settings.db_connect_timeout_seconds
                ) as conn:
                    await conn.fetchval(
                        "SELECT 1",
                        timeout=self._settings.db_connect_timeout_seconds,
                    )
            else:
                sanitized_dsn, removed_params = sanitize_database_dsn(dsn)
                if removed_params:
                    logger.info(
                        "database_dsn_sanitized",
                        extra={
                            "driver": self.DRIVER_NAME,
                            "removed_params": removed_params,
                        },
                    )
                temp_conn = await asyncpg.connect(
                    dsn=sanitized_dsn,
                    timeout=self._settings.db_connect_timeout_seconds,
                    command_timeout=self._settings.db_command_timeout_seconds,
                    statement_cache_size=self._settings.db_statement_cache_size,
                )
                await temp_conn.fetchval(
                    "SELECT 1",
                    timeout=self._settings.db_connect_timeout_seconds,
                )
        except Exception as exc:
            logger.warning(
                "database_ping_failed",
                extra={
                    "driver": self.DRIVER_NAME,
                    "error_type": type(exc).__name__,
                },
            )
            return DatabaseCheckResult(
                status="unavailable",
                configured=True,
                connected=False,
                driver=self.DRIVER_NAME,
                message=_classify_connection_error(exc),
            )
        finally:
            if temp_conn is not None:
                await temp_conn.close()

        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return DatabaseCheckResult(
            status="connected",
            configured=True,
            connected=True,
            driver=self.DRIVER_NAME,
            latency_ms=latency_ms,
            message="Database connectivity check succeeded.",
        )

    def _require_pool(self) -> asyncpg.Pool:
        if self._pool is None:
            raise RuntimeError("Database connection pool is not initialized.")
        return self._pool

    @asynccontextmanager
    async def user_transaction(
        self, claims: VerifiedJwtClaims
    ) -> AsyncIterator[asyncpg.Connection]:
        """Run user-scoped queries under RLS inside a single transaction.

        Accepts ONLY a sealed `VerifiedJwtClaims` instance produced by
        `SupabaseJwtVerifier.verify_token`. Sets `SET LOCAL ROLE authenticated`
        and transaction-local `request.jwt.claims` on PostgreSQL, preventing
        claims or role state from leaking across pooled connections on
        Transaction Pooler (6543). Terminates the connection if role setup
        fails or state is not clean after the transaction exits.
        """
        if not isinstance(claims, VerifiedJwtClaims):
            raise TypeError(
                "user_transaction requires a VerifiedJwtClaims instance from JWT verification."
            )
        claims_json = claims.to_pg_claims_json()
        pool = self._require_pool()
        conn = await pool.acquire(timeout=self._settings.db_connect_timeout_seconds)
        tainted = False
        try:
            tx = conn.transaction()
            await tx.start()
            try:
                await conn.execute("SET LOCAL ROLE authenticated")
                await conn.execute(
                    "SELECT set_config('request.jwt.claims', $1, true)",
                    claims_json,
                )
            except BaseException:
                tainted = True
                try:
                    await tx.rollback()
                except Exception:
                    pass
                raise

            try:
                yield conn
            except BaseException:
                try:
                    await tx.rollback()
                except Exception:
                    tainted = True
                raise
            else:
                try:
                    await tx.commit()
                except BaseException:
                    tainted = True
                    raise
        finally:
            if not tainted:
                try:
                    if conn.is_in_transaction():
                        tainted = True
                    else:
                        state = await conn.fetchrow(
                            """
                            SELECT
                                current_user AS cur_user,
                                session_user AS sess_user,
                                COALESCE(current_setting('request.jwt.claims', true), '') AS claims
                            """
                        )
                        if (
                            state is None
                            or state["cur_user"] != state["sess_user"]
                            or state["claims"] != ""
                        ):
                            tainted = True
                except Exception:
                    tainted = True

            if tainted:
                logger.warning("database_connection_terminated_after_tx_guard")
                conn.terminate()
            await pool.release(conn)

    @asynccontextmanager
    async def system_transaction(self) -> AsyncIterator[asyncpg.Connection]:
        """Run backend-only privileged operations inside a single transaction.

        Restricted strictly to infrastructure tasks (onboarding bootstrap,
        background workers, approval orchestration, billing/usage ledger).
        Never use this wrapper for normal user-scoped CRUD routes.
        """
        pool = self._require_pool()
        async with pool.acquire(timeout=self._settings.db_connect_timeout_seconds) as conn:
            async with conn.transaction():
                yield conn
