-- Rollback 0012 (reverts default back to original 0005 value)
ALTER TABLE public.legal_sources
    ALTER COLUMN authority_level SET DEFAULT 'primary';
DELETE FROM private.schema_migrations WHERE version = '0012';
