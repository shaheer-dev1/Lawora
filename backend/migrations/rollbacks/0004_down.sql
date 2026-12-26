-- Rollback 0004 (DEV/EMPTY STAGING ONLY)
DROP TABLE IF EXISTS public.reminders;
DROP TABLE IF EXISTS public.tasks;
DROP TABLE IF EXISTS public.hearings;
DELETE FROM private.schema_migrations WHERE version = '0004';
