-- Rollback 0010 (DEV/EMPTY STAGING ONLY)
DO $$
DECLARE
    pol RECORD;
    t   TEXT;
BEGIN
    FOR pol IN
        SELECT tablename, policyname FROM pg_policies WHERE schemaname = 'public'
    LOOP
        EXECUTE format('DROP POLICY IF EXISTS %I ON public.%I', pol.policyname, pol.tablename);
    END LOOP;

    FOREACH t IN ARRAY ARRAY[
        'profiles', 'law_firms', 'firm_memberships',
        'clients', 'cases', 'case_parties', 'case_events',
        'case_documents', 'document_analyses', 'extracted_entities', 'document_chunks',
        'hearings', 'tasks', 'reminders',
        'legal_sources', 'legal_documents', 'legal_document_chunks',
        'legal_research_sessions', 'legal_research_results', 'citations',
        'agent_runs', 'agent_steps', 'agent_tool_calls', 'agent_approvals', 'agent_execution_logs',
        'generated_reports', 'notifications', 'subscriptions', 'usage_records'
    ] LOOP
        EXECUTE format('ALTER TABLE public.%I DISABLE ROW LEVEL SECURITY', t);
    END LOOP;
END;
$$;

DROP TRIGGER IF EXISTS trg_cases_assignee_member ON public.cases;
DROP TRIGGER IF EXISTS trg_hearings_assignee_member ON public.hearings;
DROP TRIGGER IF EXISTS trg_tasks_assignee_member ON public.tasks;
DROP TRIGGER IF EXISTS trg_approvals_approver_member ON public.agent_approvals;
DROP TRIGGER IF EXISTS trg_agent_approvals_rules ON public.agent_approvals;
DROP TRIGGER IF EXISTS trg_cases_update_role_guard ON public.cases;
DROP TRIGGER IF EXISTS trg_law_firms_update_role_guard ON public.law_firms;

DROP TRIGGER IF EXISTS trg_profiles_immutable ON public.profiles;
DROP TRIGGER IF EXISTS trg_law_firms_immutable ON public.law_firms;
DROP TRIGGER IF EXISTS trg_firm_memberships_immutable ON public.firm_memberships;
DROP TRIGGER IF EXISTS trg_clients_immutable ON public.clients;
DROP TRIGGER IF EXISTS trg_cases_immutable ON public.cases;
DROP TRIGGER IF EXISTS trg_case_parties_immutable ON public.case_parties;
DROP TRIGGER IF EXISTS trg_case_events_immutable ON public.case_events;
DROP TRIGGER IF EXISTS trg_case_documents_immutable ON public.case_documents;
DROP TRIGGER IF EXISTS trg_hearings_immutable ON public.hearings;
DROP TRIGGER IF EXISTS trg_tasks_immutable ON public.tasks;
DROP TRIGGER IF EXISTS trg_reminders_immutable ON public.reminders;
DROP TRIGGER IF EXISTS trg_legal_sources_immutable ON public.legal_sources;
DROP TRIGGER IF EXISTS trg_legal_documents_immutable ON public.legal_documents;
DROP TRIGGER IF EXISTS trg_research_sessions_immutable ON public.legal_research_sessions;
DROP TRIGGER IF EXISTS trg_citations_immutable ON public.citations;
DROP TRIGGER IF EXISTS trg_generated_reports_immutable ON public.generated_reports;
DROP TRIGGER IF EXISTS trg_notifications_immutable ON public.notifications;

DROP FUNCTION IF EXISTS private.enforce_law_firm_update_roles();
DROP FUNCTION IF EXISTS private.enforce_case_update_roles();
DROP FUNCTION IF EXISTS private.enforce_approval_rules();
DROP FUNCTION IF EXISTS private.enforce_firm_member_assignee();
DROP FUNCTION IF EXISTS private.can_access_agent_run(UUID, UUID);
DROP FUNCTION IF EXISTS private.can_access_research_session(UUID, UUID);
DROP FUNCTION IF EXISTS private.can_access_analysis(UUID, UUID);
DROP FUNCTION IF EXISTS private.can_access_document(UUID, UUID);
DROP FUNCTION IF EXISTS private.can_manage_case(UUID, UUID);
DROP FUNCTION IF EXISTS private.can_access_case(UUID, UUID);
DROP FUNCTION IF EXISTS private.is_workspace_personal(UUID);
DROP FUNCTION IF EXISTS private.has_firm_role(UUID, TEXT[]);
DROP FUNCTION IF EXISTS private.is_firm_member(UUID);

REVOKE USAGE ON SCHEMA private FROM authenticated;
DELETE FROM private.schema_migrations WHERE version = '0010';
