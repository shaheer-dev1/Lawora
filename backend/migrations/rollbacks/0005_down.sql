-- Rollback 0005 (DEV/EMPTY STAGING ONLY)
DROP TABLE IF EXISTS public.legal_document_chunks;
DROP TABLE IF EXISTS public.legal_documents;
DROP TABLE IF EXISTS public.legal_sources;
DROP FUNCTION IF EXISTS private.enforce_legal_corpus_tenant();
DELETE FROM private.schema_migrations WHERE version = '0005';
