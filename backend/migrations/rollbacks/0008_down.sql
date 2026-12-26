-- Rollback 0008 (DEV/EMPTY STAGING ONLY)
DROP TRIGGER IF EXISTS trg_research_results_ref_tenant ON public.legal_research_results;
DROP TABLE IF EXISTS public.citations;
DROP TABLE IF EXISTS public.extracted_entities;
DROP TABLE IF EXISTS public.document_analyses;
DROP FUNCTION IF EXISTS private.enforce_research_ref_tenant();
DELETE FROM private.schema_migrations WHERE version = '0008';
