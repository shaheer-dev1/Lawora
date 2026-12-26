-- =============================================================================
-- 0011_storage_buckets_and_policies.sql
-- Creates 3 private buckets (`public = false`) and SELECT-only RLS policies on
-- storage.objects aligned 1:1 with backing database metadata rows.
-- All INSERT/UPDATE/DELETE go exclusively through FastAPI (no client write policies).
--
-- NOTE: On managed Supabase, `storage.objects` is owned by `supabase_storage_admin`.
-- If CREATE POLICY fails with insufficient_privilege from `postgres`, run the
-- policy statements via the Supabase Dashboard SQL Editor as the elevated owner.
-- =============================================================================

INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES
    (
        'case-documents',
        'case-documents',
        false,
        26214400,
        ARRAY[
            'application/pdf',
            'image/png',
            'image/jpeg',
            'image/webp',
            'image/tiff',
            'text/plain',
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        ]
    ),
    (
        'generated-reports',
        'generated-reports',
        false,
        26214400,
        ARRAY['application/pdf']
    ),
    (
        'legal-references',
        'legal-references',
        false,
        52428800,
        ARRAY['application/pdf', 'text/plain']
    )
ON CONFLICT (id) DO UPDATE SET
    public = EXCLUDED.public,
    file_size_limit = EXCLUDED.file_size_limit,
    allowed_mime_types = EXCLUDED.allowed_mime_types;

CREATE POLICY case_documents_storage_select ON storage.objects
    FOR SELECT TO authenticated
    USING (
        bucket_id = 'case-documents'
        AND array_length(storage.foldername(name), 1) = 3
        AND name ~ '^[0-9a-f-]{36}/[0-9a-f-]{36}/[0-9a-f-]{36}/[0-9a-f-]{36}\.[a-z0-9]{1,10}$'
        AND EXISTS (
            SELECT 1
            FROM public.case_documents d
            WHERE d.storage_bucket = 'case-documents'
              AND d.storage_path = name
              AND d.firm_id = private.try_cast_uuid((storage.foldername(name))[1])
              AND d.case_id = private.try_cast_uuid((storage.foldername(name))[2])
              AND d.id = private.try_cast_uuid((storage.foldername(name))[3])
              AND private.can_access_document(d.firm_id, d.id)
        )
    );

CREATE POLICY generated_reports_storage_select ON storage.objects
    FOR SELECT TO authenticated
    USING (
        bucket_id = 'generated-reports'
        AND array_length(storage.foldername(name), 1) = 2
        AND name ~ '^[0-9a-f-]{36}/([0-9a-f-]{36}|firm)/[0-9a-f-]{36}\.pdf$'
        AND EXISTS (
            SELECT 1
            FROM public.generated_reports r
            WHERE r.storage_bucket = 'generated-reports'
              AND r.storage_path = name
              AND r.firm_id = private.try_cast_uuid((storage.foldername(name))[1])
              AND private.is_firm_member(r.firm_id)
              AND (r.case_id IS NULL OR private.can_access_case(r.firm_id, r.case_id))
              AND (r.visibility = 'firm' OR r.generated_by = (SELECT auth.uid()))
              AND (
                  r.report_type <> 'firm_activity'
                  OR private.has_firm_role(r.firm_id, ARRAY['owner', 'admin'])
                  OR r.generated_by = (SELECT auth.uid())
              )
        )
    );

CREATE POLICY legal_references_storage_select ON storage.objects
    FOR SELECT TO authenticated
    USING (
        bucket_id = 'legal-references'
        AND EXISTS (
            SELECT 1
            FROM public.legal_documents ld
            WHERE ld.storage_bucket = 'legal-references'
              AND ld.storage_path = name
              AND (
                  (
                      (storage.foldername(name))[1] = 'global'
                      AND array_length(storage.foldername(name), 1) = 2
                      AND ld.firm_id IS NULL
                  )
                  OR (
                      (storage.foldername(name))[1] = 'firms'
                      AND array_length(storage.foldername(name), 1) = 3
                      AND ld.firm_id = private.try_cast_uuid((storage.foldername(name))[2])
                      AND private.is_firm_member(ld.firm_id)
                  )
              )
        )
    );
