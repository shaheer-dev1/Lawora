-- Rollback 0003 (DEV/EMPTY STAGING ONLY)
DROP TABLE IF EXISTS public.case_events;
DROP TABLE IF EXISTS public.case_parties;
DROP TABLE IF EXISTS public.cases;
DROP TABLE IF EXISTS public.clients;
DELETE FROM private.schema_migrations WHERE version = '0003';
