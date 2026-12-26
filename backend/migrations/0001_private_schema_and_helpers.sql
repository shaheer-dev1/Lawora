-- =============================================================================
-- 0001_private_schema_and_helpers.sql
-- Creates non-API-exposed `private` schema, migration tracking table, and
-- reusable trigger / safe-cast helper functions.
-- NOTE: pgvector is intentionally NOT installed in Phase 2B (deferred to RAG).
-- =============================================================================

CREATE SCHEMA IF NOT EXISTS private;

REVOKE ALL ON SCHEMA private FROM PUBLIC;
REVOKE ALL ON SCHEMA private FROM anon;

ALTER DEFAULT PRIVILEGES IN SCHEMA private
    REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

CREATE TABLE IF NOT EXISTS private.schema_migrations (
    version         TEXT PRIMARY KEY,
    checksum_sha256 TEXT NOT NULL,
    applied_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Automatically maintain `updated_at` timestamps on mutable tables.
CREATE OR REPLACE FUNCTION private.set_updated_at()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END;
$$;

-- Blocks UPDATE changes to column names supplied via trigger arguments (TG_ARGV).
-- Never pass nullable FK columns targeted by `ON DELETE SET NULL (<col>)`.
CREATE OR REPLACE FUNCTION private.prevent_immutable_column_change()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
    v_col TEXT;
    v_old JSONB;
    v_new JSONB;
    i     INTEGER;
BEGIN
    v_old := to_jsonb(OLD);
    v_new := to_jsonb(NEW);
    FOR i IN 0 .. TG_NARGS - 1 LOOP
        v_col := TG_ARGV[i];
        IF (v_old -> v_col) IS DISTINCT FROM (v_new -> v_col) THEN
            RAISE EXCEPTION 'Column % on %.% is immutable.',
                v_col, TG_TABLE_SCHEMA, TG_TABLE_NAME
                USING ERRCODE = '42501';
        END IF;
    END LOOP;
    RETURN NEW;
END;
$$;

-- Safely parses a strict lowercase UUID string without raising cast errors.
CREATE OR REPLACE FUNCTION private.try_cast_uuid(p_text TEXT)
RETURNS UUID
LANGUAGE sql
IMMUTABLE
SET search_path = ''
AS $$
    SELECT CASE
        WHEN p_text ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
            THEN p_text::uuid
        ELSE NULL
    END;
$$;

REVOKE ALL ON FUNCTION private.set_updated_at() FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION private.prevent_immutable_column_change() FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION private.try_cast_uuid(TEXT) FROM PUBLIC, anon;
