-- Rollback 0009 (DEV/EMPTY STAGING ONLY)
DROP TABLE IF EXISTS public.usage_records;
DROP TABLE IF EXISTS public.subscriptions;
DROP TABLE IF EXISTS public.notifications;
DROP TABLE IF EXISTS public.generated_reports;
DROP FUNCTION IF EXISTS private.enforce_generated_report_path();
DELETE FROM private.schema_migrations WHERE version = '0009';
