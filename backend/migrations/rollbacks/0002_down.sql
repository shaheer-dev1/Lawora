-- Rollback 0002 (DEV/EMPTY STAGING ONLY)
ALTER TABLE public.profiles DROP CONSTRAINT IF EXISTS fk_profiles_default_firm;
DROP TABLE IF EXISTS public.firm_memberships;
DROP TABLE IF EXISTS public.law_firms;
DROP TABLE IF EXISTS public.profiles;
DELETE FROM private.schema_migrations WHERE version = '0002';
