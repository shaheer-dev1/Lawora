-- Rollback 0007 (DEV/EMPTY STAGING ONLY)
DROP TABLE IF EXISTS public.agent_execution_logs;
DROP TABLE IF EXISTS public.agent_approvals;
DROP TABLE IF EXISTS public.agent_tool_calls;
DROP TABLE IF EXISTS public.agent_steps;
DROP TABLE IF EXISTS public.agent_runs;
DELETE FROM private.schema_migrations WHERE version = '0007';
