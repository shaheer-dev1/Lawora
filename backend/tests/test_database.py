import asyncpg.connect_utils as connect_utils
import pytest

from app.config.settings import Settings
from app.database.connection import DatabaseManager, sanitize_database_dsn


def test_sanitize_dsn_strips_pgbouncer_and_preserves_other_params() -> None:
    dsn = (
        "postgresql://postgres.ref:p%40ss%23word@"
        "aws-0-us-east-1.pooler.supabase.com:6543/postgres"
        "?sslmode=require&pgbouncer=true&application_name=casediary"
    )

    sanitized, removed = sanitize_database_dsn(dsn)

    assert removed == ["pgbouncer"]
    assert "pgbouncer" not in sanitized.lower()
    assert "p%40ss%23word" in sanitized
    assert "sslmode=require" in sanitized
    assert "application_name=casediary" in sanitized

    addrs, params, *_ = connect_utils._parse_connect_arguments(
        dsn=sanitized,
        host=None,
        port=None,
        user=None,
        password=None,
        passfile=None,
        service=None,
        servicefile=None,
        database=None,
        ssl=None,
        direct_tls=None,
        command_timeout=30.0,
        statement_cache_size=0,
        max_cached_statement_lifetime=300,
        max_cacheable_statement_size=15360,
        server_settings=None,
        target_session_attrs=None,
        krbsrvname=None,
        gsslib=None,
    )
    assert addrs == [("aws-0-us-east-1.pooler.supabase.com", 6543)]
    assert params.server_settings == {"application_name": "casediary"}
    assert "pgbouncer" not in (params.server_settings or {})


def test_sanitize_dsn_handles_case_insensitive_only_pgbouncer_param() -> None:
    dsn = "postgresql://postgres:pw@db.example.com:6543/postgres?PGBOUNCER=true"

    sanitized, removed = sanitize_database_dsn(dsn)

    assert removed == ["pgbouncer"]
    assert sanitized == "postgresql://postgres:pw@db.example.com:6543/postgres"


def test_sanitize_dsn_leaves_clean_dsn_unchanged() -> None:
    dsn = "postgresql://postgres:pw@db.example.com:6543/postgres?sslmode=require"

    sanitized, removed = sanitize_database_dsn(dsn)

    assert removed == []
    assert sanitized == dsn


async def test_database_manager_passes_sanitized_dsn_and_separate_timeouts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    class _FakePool:
        async def close(self) -> None:
            return None

    async def _fake_create_pool(**kwargs: object) -> _FakePool:
        captured.update(kwargs)
        return _FakePool()

    monkeypatch.setattr("app.database.connection.asyncpg.create_pool", _fake_create_pool)

    settings = Settings(
        _env_file=None,
        database_url=(
            "postgresql://postgres.ref:pw@"
            "aws-0-us-east-1.pooler.supabase.com:6543/postgres"
            "?sslmode=require&pgbouncer=true"
        ),
        db_connect_timeout_seconds=4.0,
        db_command_timeout_seconds=25.0,
        db_statement_cache_size=0,
    )
    manager = DatabaseManager(settings=settings)
    await manager.connect()
    await manager.disconnect()

    assert "pgbouncer" not in str(captured["dsn"]).lower()
    assert "sslmode=require" in str(captured["dsn"])
    assert captured["timeout"] == 4.0
    assert captured["command_timeout"] == 25.0
    assert captured["statement_cache_size"] == 0
