"""Lightweight transactional SQL migration runner using asyncpg.

Usage (from backend/):
    python -m migrations.runner --dry-run
    python -m migrations.runner --apply
    python -m migrations.runner --apply --max-version 0010
    python -m migrations.runner --verify
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import asyncpg

from app.config.settings import get_settings
from app.database.connection import sanitize_database_dsn

MIGRATIONS_DIR = Path(__file__).resolve().parent
MIGRATION_FILE_PATTERN = re.compile(r"^(\d{4})_.+\.sql$")
ADVISORY_LOCK_KEY = "casediary_migrations"


@dataclass(frozen=True)
class MigrationFile:
    version: str
    path: Path
    checksum_sha256: str
    sql: str


def discover_migrations(directory: Path = MIGRATIONS_DIR) -> list[MigrationFile]:
    migrations: list[MigrationFile] = []
    for path in sorted(directory.iterdir()):
        if not path.is_file():
            continue
        match = MIGRATION_FILE_PATTERN.match(path.name)
        if not match:
            continue
        content = path.read_text(encoding="utf-8")
        checksum = hashlib.sha256(content.encode("utf-8")).hexdigest()
        migrations.append(
            MigrationFile(
                version=match.group(1),
                path=path,
                checksum_sha256=checksum,
                sql=content,
            )
        )
    return migrations


async def _fetch_applied(conn: asyncpg.Connection) -> dict[str, str]:
    exists = await conn.fetchval(
        """
        SELECT EXISTS (
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = 'private' AND table_name = 'schema_migrations'
        )
        """
    )
    if not exists:
        return {}
    rows = await conn.fetch(
        "SELECT version, checksum_sha256 FROM private.schema_migrations ORDER BY version"
    )
    return {row["version"]: row["checksum_sha256"] for row in rows}


async def _verify_schema(conn: asyncpg.Connection) -> None:
    tables = await conn.fetch(
        """
        SELECT c.relname AS table_name, c.relrowsecurity
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'r'
        ORDER BY c.relname
        """
    )
    no_rls = [row["table_name"] for row in tables if not row["relrowsecurity"]]
    vector_installed = await conn.fetchval(
        "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')"
    )
    embedding_cols = await conn.fetch(
        """
        SELECT table_name, column_name
        FROM information_schema.columns
        WHERE table_schema = 'public' AND column_name = 'embedding'
        """
    )
    unrestricted = await conn.fetch(
        """
        SELECT tablename, policyname
        FROM pg_policies
        WHERE schemaname = 'public'
          AND (qual = 'true' OR with_check = 'true')
        """
    )
    anon_grants = await conn.fetch(
        """
        SELECT table_name, privilege_type
        FROM information_schema.table_privileges
        WHERE table_schema = 'public' AND grantee = 'anon'
        """
    )
    unsafe_definer = await conn.fetch(
        """
        SELECT p.proname
        FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = 'private'
          AND p.prosecdef = true
          AND (p.proconfig IS NULL OR NOT ('search_path=""' = ANY (p.proconfig)))
        """
    )
    composite_set_null = await conn.fetchval(
        """
        SELECT count(*)
        FROM pg_constraint c
        JOIN pg_namespace n ON n.oid = c.connamespace
        WHERE n.nspname = 'public'
          AND c.contype = 'f'
          AND c.confdeltype = 'n'
          AND array_length(c.conkey, 1) > 1
          AND array_length(c.confdelsetcols, 1) = 1
        """
    )
    buckets = await conn.fetch(
        "SELECT id, public, file_size_limit FROM storage.buckets ORDER BY id"
    )
    storage_policies = await conn.fetch(
        """
        SELECT policyname, cmd
        FROM pg_policies
        WHERE schemaname = 'storage' AND tablename = 'objects'
        ORDER BY policyname
        """
    )

    print(f"public_table_count: {len(tables)}")
    print(f"tables_without_rls: {no_rls}")
    print(f"vector_extension_installed: {vector_installed}")
    print(f"embedding_columns: {[dict(r) for r in embedding_cols]}")
    print(f"unrestricted_true_policies: {[dict(r) for r in unrestricted]}")
    print(f"anon_table_privileges: {[dict(r) for r in anon_grants]}")
    print(f"unsafe_security_definer_functions: {[r['proname'] for r in unsafe_definer]}")
    print(f"composite_set_null_single_col_fks: {composite_set_null}")
    print(f"storage_buckets: {[dict(r) for r in buckets]}")
    print(f"storage_object_policies: {[dict(r) for r in storage_policies]}")


async def run(args: argparse.Namespace) -> int:
    settings = get_settings()
    dsn = settings.database_url_value
    if not dsn:
        print("ERROR: DATABASE_URL is not configured.", file=sys.stderr)
        return 1

    sanitized_dsn, _ = sanitize_database_dsn(dsn)
    migrations = discover_migrations()
    if args.max_version:
        migrations = [m for m in migrations if m.version <= args.max_version]

    conn = await asyncpg.connect(
        dsn=sanitized_dsn,
        timeout=settings.db_connect_timeout_seconds,
        command_timeout=max(settings.db_command_timeout_seconds, 60.0),
        statement_cache_size=settings.db_statement_cache_size,
    )
    try:
        if args.verify:
            await _verify_schema(conn)
            return 0

        applied = await _fetch_applied(conn)
        for m in migrations:
            if m.version in applied and applied[m.version] != m.checksum_sha256:
                print(
                    f"ERROR: Checksum drift detected for migration {m.version} ({m.path.name}).",
                    file=sys.stderr,
                )
                return 2

        pending = [m for m in migrations if m.version not in applied]
        if not pending:
            print("No pending migrations.")
            return 0

        if args.dry_run:
            print("Pending migrations (dry-run):")
            for m in pending:
                print(f"  - {m.version}: {m.path.name} (sha256:{m.checksum_sha256[:12]})")
            return 0

        for m in pending:
            print(f"Applying {m.path.name}...")
            async with conn.transaction():
                # Transaction-scoped lock works safely on Supavisor transaction pooler (6543).
                await conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
                    ADVISORY_LOCK_KEY,
                )
                await conn.execute(m.sql)
                await conn.execute(
                    """
                    INSERT INTO private.schema_migrations (version, checksum_sha256)
                    VALUES ($1, $2)
                    """,
                    m.version,
                    m.checksum_sha256,
                )
            print(f"  Applied {m.version} OK.")
        return 0
    finally:
        await conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="CaseDiary AI SQL migration runner")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dry-run", action="store_true")
    group.add_argument("--apply", action="store_true")
    group.add_argument("--verify", action="store_true")
    parser.add_argument("--max-version", type=str, default=None)
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
