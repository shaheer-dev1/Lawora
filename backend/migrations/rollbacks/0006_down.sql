-- Rollback 0006 (DEV/EMPTY STAGING ONLY)
DROP TABLE IF EXISTS public.legal_research_results;
DROP TABLE IF EXISTS public.legal_research_sessions;
DROP TABLE IF EXISTS public.document_chunks;
DROP TABLE IF EXISTS public.case_documents;
DELETE FROM private.schema_migrations WHERE version = '0006';
