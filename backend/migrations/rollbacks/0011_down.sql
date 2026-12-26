-- Rollback 0011 (DEV/EMPTY STAGING ONLY — do NOT run on populated production)
DROP POLICY IF EXISTS legal_references_storage_select ON storage.objects;
DROP POLICY IF EXISTS generated_reports_storage_select ON storage.objects;
DROP POLICY IF EXISTS case_documents_storage_select ON storage.objects;

DELETE FROM storage.buckets
WHERE id IN ('case-documents', 'generated-reports', 'legal-references');

DELETE FROM private.schema_migrations WHERE version = '0011';
