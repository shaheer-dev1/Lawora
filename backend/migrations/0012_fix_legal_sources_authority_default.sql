-- =============================================================================
-- 0012_fix_legal_sources_authority_default.sql
-- Forward-fix migration: align legal_sources.authority_level default ('statutory')
-- with ck_legal_sources_authority CHECK constraint.
-- (Caught by live Stage H integration testing.)
-- =============================================================================

ALTER TABLE public.legal_sources
    ALTER COLUMN authority_level SET DEFAULT 'statutory';
