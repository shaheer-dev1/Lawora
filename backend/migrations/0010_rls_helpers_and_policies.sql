-- =============================================================================
-- 0010_rls_helpers_and_policies.sql
-- Security hardening: private SECURITY DEFINER helpers, integrity/immutability
-- triggers, ENABLE ROW LEVEL SECURITY on all 29 tables, REVOKE anon/PUBLIC,
-- least-privilege column GRANTs, and full RLS policy set.
-- =============================================================================

GRANT USAGE ON SCHEMA private TO authenticated;

-- -----------------------------------------------------------------------------
-- 1. Recursion-safe SECURITY DEFINER authorization helpers (SET search_path='')
-- -----------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION private.is_firm_member(p_firm_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT CASE
        WHEN p_firm_id IS NULL OR (SELECT auth.uid()) IS NULL THEN false
        ELSE EXISTS (
            SELECT 1
            FROM public.firm_memberships fm
            JOIN public.law_firms lf ON lf.id = fm.firm_id
            WHERE fm.firm_id = p_firm_id
              AND fm.user_id = (SELECT auth.uid())
              AND fm.status = 'active'
              AND lf.is_active = true
        )
    END;
$$;

CREATE OR REPLACE FUNCTION private.has_firm_role(p_firm_id UUID, p_roles TEXT[])
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT CASE
        WHEN p_firm_id IS NULL OR p_roles IS NULL OR (SELECT auth.uid()) IS NULL THEN false
        ELSE EXISTS (
            SELECT 1
            FROM public.firm_memberships fm
            JOIN public.law_firms lf ON lf.id = fm.firm_id
            WHERE fm.firm_id = p_firm_id
              AND fm.user_id = (SELECT auth.uid())
              AND fm.status = 'active'
              AND fm.role = ANY (p_roles)
              AND lf.is_active = true
        )
    END;
$$;

CREATE OR REPLACE FUNCTION private.is_workspace_personal(p_firm_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT COALESCE((
        SELECT lf.workspace_type = 'personal'
        FROM public.law_firms lf
        WHERE lf.id = p_firm_id
    ), false);
$$;

CREATE OR REPLACE FUNCTION private.can_access_case(p_firm_id UUID, p_case_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT CASE
        WHEN p_firm_id IS NULL OR p_case_id IS NULL OR (SELECT auth.uid()) IS NULL THEN false
        ELSE private.is_firm_member(p_firm_id) AND EXISTS (
            SELECT 1
            FROM public.cases c
            WHERE c.firm_id = p_firm_id
              AND c.id = p_case_id
              AND (
                  c.visibility = 'firm'
                  OR c.owner_user_id = (SELECT auth.uid())
                  OR c.assigned_lawyer_id = (SELECT auth.uid())
              )
        )
    END;
$$;

CREATE OR REPLACE FUNCTION private.can_manage_case(p_firm_id UUID, p_case_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT CASE
        WHEN p_firm_id IS NULL OR p_case_id IS NULL OR (SELECT auth.uid()) IS NULL THEN false
        ELSE private.has_firm_role(p_firm_id, ARRAY['owner', 'admin', 'lawyer', 'paralegal'])
             AND EXISTS (
                SELECT 1
                FROM public.cases c
                WHERE c.firm_id = p_firm_id
                  AND c.id = p_case_id
                  AND (
                      c.visibility = 'firm'
                      OR c.owner_user_id = (SELECT auth.uid())
                      OR c.assigned_lawyer_id = (SELECT auth.uid())
                  )
            )
    END;
$$;

CREATE OR REPLACE FUNCTION private.can_access_document(p_firm_id UUID, p_document_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT CASE
        WHEN p_firm_id IS NULL OR p_document_id IS NULL OR (SELECT auth.uid()) IS NULL THEN false
        ELSE EXISTS (
            SELECT 1
            FROM public.case_documents d
            WHERE d.firm_id = p_firm_id
              AND d.id = p_document_id
              AND private.can_access_case(d.firm_id, d.case_id)
              AND (
                  d.visibility = 'firm'
                  OR d.uploaded_by = (SELECT auth.uid())
              )
        )
    END;
$$;

CREATE OR REPLACE FUNCTION private.can_access_analysis(p_firm_id UUID, p_analysis_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT CASE
        WHEN p_firm_id IS NULL OR p_analysis_id IS NULL OR (SELECT auth.uid()) IS NULL THEN false
        ELSE EXISTS (
            SELECT 1
            FROM public.document_analyses da
            WHERE da.firm_id = p_firm_id
              AND da.id = p_analysis_id
              AND private.can_access_document(da.firm_id, da.document_id)
        )
    END;
$$;

CREATE OR REPLACE FUNCTION private.can_access_research_session(p_firm_id UUID, p_session_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT CASE
        WHEN p_firm_id IS NULL OR p_session_id IS NULL OR (SELECT auth.uid()) IS NULL THEN false
        ELSE private.is_firm_member(p_firm_id) AND EXISTS (
            SELECT 1
            FROM public.legal_research_sessions s
            WHERE s.firm_id = p_firm_id
              AND s.id = p_session_id
              AND (s.case_id IS NULL OR private.can_access_case(s.firm_id, s.case_id))
              AND (s.visibility = 'firm' OR s.owner_user_id = (SELECT auth.uid()))
        )
    END;
$$;

CREATE OR REPLACE FUNCTION private.can_access_agent_run(p_firm_id UUID, p_run_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT CASE
        WHEN p_firm_id IS NULL OR p_run_id IS NULL OR (SELECT auth.uid()) IS NULL THEN false
        ELSE private.is_firm_member(p_firm_id) AND EXISTS (
            SELECT 1
            FROM public.agent_runs r
            WHERE r.firm_id = p_firm_id
              AND r.id = p_run_id
              AND (r.case_id IS NULL OR private.can_access_case(r.firm_id, r.case_id))
              AND (r.research_session_id IS NULL OR private.can_access_research_session(r.firm_id, r.research_session_id))
              AND (
                  r.case_id IS NOT NULL
                  OR r.research_session_id IS NOT NULL
                  OR r.initiated_by = (SELECT auth.uid())
                  OR private.has_firm_role(r.firm_id, ARRAY['owner', 'admin'])
              )
        )
    END;
$$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA private FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION private.try_cast_uuid(TEXT) TO authenticated;
GRANT EXECUTE ON FUNCTION private.is_firm_member(UUID) TO authenticated;
GRANT EXECUTE ON FUNCTION private.has_firm_role(UUID, TEXT[]) TO authenticated;
GRANT EXECUTE ON FUNCTION private.is_workspace_personal(UUID) TO authenticated;
GRANT EXECUTE ON FUNCTION private.can_access_case(UUID, UUID) TO authenticated;
GRANT EXECUTE ON FUNCTION private.can_manage_case(UUID, UUID) TO authenticated;
GRANT EXECUTE ON FUNCTION private.can_access_document(UUID, UUID) TO authenticated;
GRANT EXECUTE ON FUNCTION private.can_access_analysis(UUID, UUID) TO authenticated;
GRANT EXECUTE ON FUNCTION private.can_access_research_session(UUID, UUID) TO authenticated;
GRANT EXECUTE ON FUNCTION private.can_access_agent_run(UUID, UUID) TO authenticated;

-- -----------------------------------------------------------------------------
-- 2. Domain integrity & anti-escalation triggers
-- -----------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION private.enforce_firm_member_assignee()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_assignee UUID;
BEGIN
    v_assignee := NULLIF(to_jsonb(NEW) ->> TG_ARGV[0], '')::uuid;
    IF v_assignee IS NOT NULL THEN
        IF NOT EXISTS (
            SELECT 1
            FROM public.firm_memberships fm
            WHERE fm.firm_id = NEW.firm_id
              AND fm.user_id = v_assignee
              AND fm.status = 'active'
        ) THEN
            RAISE EXCEPTION 'Assigned user must be an active member of firm %.', NEW.firm_id
                USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION private.enforce_approval_rules()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    IF OLD.status <> 'pending' THEN
        RAISE EXCEPTION 'Approval decision is already finalized (%).', OLD.status
            USING ERRCODE = '23514';
    END IF;

    IF NEW.status = 'approved' THEN
        IF OLD.expires_at IS NOT NULL AND OLD.expires_at <= now() THEN
            RAISE EXCEPTION 'Cannot approve an expired request.'
                USING ERRCODE = '23514';
        END IF;
        IF NOT private.is_workspace_personal(NEW.firm_id)
           AND (NEW.decided_by IS NULL OR NEW.decided_by = NEW.requested_by) THEN
            RAISE EXCEPTION 'Self-approval is not permitted in multi-user firm workspaces.'
                USING ERRCODE = '42501';
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION private.enforce_case_update_roles()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    IF current_user = 'authenticated'
       AND NOT private.has_firm_role(NEW.firm_id, ARRAY['owner', 'admin', 'lawyer']) THEN
        IF NEW.visibility IS DISTINCT FROM OLD.visibility
           OR NEW.assigned_lawyer_id IS DISTINCT FROM OLD.assigned_lawyer_id
           OR (NEW.status = 'archived' AND OLD.status <> 'archived') THEN
            RAISE EXCEPTION 'Insufficient role to modify visibility, assignment, or archive state.'
                USING ERRCODE = '42501';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION private.enforce_law_firm_update_roles()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    IF current_user = 'authenticated'
       AND NEW.is_active IS DISTINCT FROM OLD.is_active
       AND NOT private.has_firm_role(NEW.id, ARRAY['owner']) THEN
        RAISE EXCEPTION 'Only the workspace owner may activate or deactivate a workspace.'
            USING ERRCODE = '42501';
    END IF;
    RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION private.enforce_firm_member_assignee() FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION private.enforce_approval_rules() FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION private.enforce_case_update_roles() FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION private.enforce_law_firm_update_roles() FROM PUBLIC, anon;

-- Assignee membership triggers
CREATE TRIGGER trg_cases_assignee_member
    BEFORE INSERT OR UPDATE OF assigned_lawyer_id, firm_id ON public.cases
    FOR EACH ROW EXECUTE FUNCTION private.enforce_firm_member_assignee('assigned_lawyer_id');

CREATE TRIGGER trg_hearings_assignee_member
    BEFORE INSERT OR UPDATE OF assigned_lawyer_id, firm_id ON public.hearings
    FOR EACH ROW EXECUTE FUNCTION private.enforce_firm_member_assignee('assigned_lawyer_id');

CREATE TRIGGER trg_tasks_assignee_member
    BEFORE INSERT OR UPDATE OF assigned_to, firm_id ON public.tasks
    FOR EACH ROW EXECUTE FUNCTION private.enforce_firm_member_assignee('assigned_to');

CREATE TRIGGER trg_approvals_approver_member
    BEFORE INSERT OR UPDATE OF approver_user_id, firm_id ON public.agent_approvals
    FOR EACH ROW EXECUTE FUNCTION private.enforce_firm_member_assignee('approver_user_id');

-- Approval and role-guard triggers
CREATE TRIGGER trg_agent_approvals_rules
    BEFORE UPDATE ON public.agent_approvals
    FOR EACH ROW EXECUTE FUNCTION private.enforce_approval_rules();

CREATE TRIGGER trg_cases_update_role_guard
    BEFORE UPDATE ON public.cases
    FOR EACH ROW EXECUTE FUNCTION private.enforce_case_update_roles();

CREATE TRIGGER trg_law_firms_update_role_guard
    BEFORE UPDATE ON public.law_firms
    FOR EACH ROW EXECUTE FUNCTION private.enforce_law_firm_update_roles();

-- Immutable columns triggers (exclude nullable FK columns targeted by SET NULL)
CREATE TRIGGER trg_profiles_immutable
    BEFORE UPDATE ON public.profiles
    FOR EACH ROW EXECUTE FUNCTION private.prevent_immutable_column_change('id', 'created_at');

CREATE TRIGGER trg_law_firms_immutable
    BEFORE UPDATE ON public.law_firms
    FOR EACH ROW EXECUTE FUNCTION private.prevent_immutable_column_change('id', 'workspace_type', 'owner_user_id', 'created_at');

CREATE TRIGGER trg_firm_memberships_immutable
    BEFORE UPDATE ON public.firm_memberships
    FOR EACH ROW EXECUTE FUNCTION private.prevent_immutable_column_change('id', 'firm_id', 'invited_email', 'invited_by', 'created_at');

CREATE TRIGGER trg_clients_immutable
    BEFORE UPDATE ON public.clients
    FOR EACH ROW EXECUTE FUNCTION private.prevent_immutable_column_change('id', 'firm_id', 'owner_user_id', 'created_at');

CREATE TRIGGER trg_cases_immutable
    BEFORE UPDATE ON public.cases
    FOR EACH ROW EXECUTE FUNCTION private.prevent_immutable_column_change('id', 'firm_id', 'owner_user_id', 'created_at');

CREATE TRIGGER trg_case_parties_immutable
    BEFORE UPDATE ON public.case_parties
    FOR EACH ROW EXECUTE FUNCTION private.prevent_immutable_column_change('id', 'firm_id', 'case_id', 'created_at');

CREATE TRIGGER trg_case_events_immutable
    BEFORE UPDATE ON public.case_events
    FOR EACH ROW EXECUTE FUNCTION private.prevent_immutable_column_change('id', 'firm_id', 'case_id', 'created_by', 'created_at');

CREATE TRIGGER trg_case_documents_immutable
    BEFORE UPDATE ON public.case_documents
    FOR EACH ROW EXECUTE FUNCTION private.prevent_immutable_column_change(
        'id', 'firm_id', 'case_id', 'uploaded_by', 'storage_bucket',
        'storage_path', 'mime_type', 'file_size_bytes', 'sha256_checksum', 'created_at'
    );

CREATE TRIGGER trg_hearings_immutable
    BEFORE UPDATE ON public.hearings
    FOR EACH ROW EXECUTE FUNCTION private.prevent_immutable_column_change('id', 'firm_id', 'case_id', 'created_at');

CREATE TRIGGER trg_tasks_immutable
    BEFORE UPDATE ON public.tasks
    FOR EACH ROW EXECUTE FUNCTION private.prevent_immutable_column_change('id', 'firm_id', 'created_by', 'created_at');

CREATE TRIGGER trg_reminders_immutable
    BEFORE UPDATE ON public.reminders
    FOR EACH ROW EXECUTE FUNCTION private.prevent_immutable_column_change('id', 'firm_id', 'user_id', 'created_at');

CREATE TRIGGER trg_legal_sources_immutable
    BEFORE UPDATE ON public.legal_sources
    FOR EACH ROW EXECUTE FUNCTION private.prevent_immutable_column_change('id', 'firm_id', 'created_at');

CREATE TRIGGER trg_legal_documents_immutable
    BEFORE UPDATE ON public.legal_documents
    FOR EACH ROW EXECUTE FUNCTION private.prevent_immutable_column_change('id', 'firm_id', 'source_id', 'storage_bucket', 'storage_path', 'created_at');

CREATE TRIGGER trg_research_sessions_immutable
    BEFORE UPDATE ON public.legal_research_sessions
    FOR EACH ROW EXECUTE FUNCTION private.prevent_immutable_column_change('id', 'firm_id', 'owner_user_id', 'created_at');

CREATE TRIGGER trg_citations_immutable
    BEFORE UPDATE ON public.citations
    FOR EACH ROW EXECUTE FUNCTION private.prevent_immutable_column_change('id', 'firm_id', 'created_by', 'created_at');

CREATE TRIGGER trg_generated_reports_immutable
    BEFORE UPDATE ON public.generated_reports
    FOR EACH ROW EXECUTE FUNCTION private.prevent_immutable_column_change('id', 'firm_id', 'generated_by', 'storage_bucket', 'storage_path', 'created_at');

CREATE TRIGGER trg_notifications_immutable
    BEFORE UPDATE ON public.notifications
    FOR EACH ROW EXECUTE FUNCTION private.prevent_immutable_column_change('id', 'firm_id', 'user_id', 'created_at');

-- -----------------------------------------------------------------------------
-- 3. Enable RLS on all 29 public tables & reset privileges
-- -----------------------------------------------------------------------------

DO $$
DECLARE
    t TEXT;
BEGIN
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
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
    END LOOP;
END;
$$;

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC, anon, authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    REVOKE ALL ON TABLES FROM PUBLIC, anon, authenticated;

-- Least-privilege table and column grants to `authenticated`
GRANT SELECT, UPDATE (
    full_name, phone, bar_license_number, avatar_storage_path,
    timezone, locale, default_firm_id, onboarding_completed
) ON public.profiles TO authenticated;

GRANT SELECT, DELETE, UPDATE (
    name, slug, jurisdiction, city, registration_number, billing_email, is_active
) ON public.law_firms TO authenticated;

GRANT SELECT, INSERT, DELETE, UPDATE (role, status, joined_at)
    ON public.firm_memberships TO authenticated;

GRANT SELECT, INSERT, UPDATE, DELETE ON public.clients TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.cases TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.case_parties TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.case_events TO authenticated;

GRANT SELECT, DELETE, UPDATE (original_filename, document_category, visibility)
    ON public.case_documents TO authenticated;

GRANT SELECT, DELETE ON public.document_analyses TO authenticated;
GRANT SELECT, DELETE, UPDATE (verified_by, verified_at)
    ON public.extracted_entities TO authenticated;
GRANT SELECT ON public.document_chunks TO authenticated;

GRANT SELECT, INSERT, UPDATE, DELETE ON public.hearings TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.tasks TO authenticated;
GRANT SELECT, INSERT, DELETE, UPDATE (title, remind_at, channel, status, acknowledged_at)
    ON public.reminders TO authenticated;

GRANT SELECT, INSERT, UPDATE, DELETE ON public.legal_sources TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.legal_documents TO authenticated;
GRANT SELECT ON public.legal_document_chunks TO authenticated;

GRANT SELECT, INSERT, UPDATE, DELETE ON public.legal_research_sessions TO authenticated;
GRANT SELECT ON public.legal_research_results TO authenticated;
GRANT SELECT, INSERT, DELETE, UPDATE (
    citation_text, quoted_excerpt, pinpoint_ref,
    verification_status, verified_by, verified_at
) ON public.citations TO authenticated;

GRANT SELECT ON public.agent_runs TO authenticated;
GRANT SELECT ON public.agent_steps TO authenticated;
GRANT SELECT ON public.agent_tool_calls TO authenticated;
GRANT SELECT ON public.agent_approvals TO authenticated;
GRANT SELECT ON public.agent_execution_logs TO authenticated;

GRANT SELECT, DELETE ON public.generated_reports TO authenticated;
GRANT SELECT, DELETE, UPDATE (is_read, read_at) ON public.notifications TO authenticated;
GRANT SELECT ON public.subscriptions TO authenticated;
GRANT SELECT ON public.usage_records TO authenticated;

-- -----------------------------------------------------------------------------
-- 4. RLS Policies (All 29 tables — zero unrestricted USING (true) policies)
-- -----------------------------------------------------------------------------

-- 1. profiles (strictly self; co-member display info exposed via FastAPI/view)
CREATE POLICY profiles_select_self ON public.profiles
    FOR SELECT TO authenticated
    USING (id = (SELECT auth.uid()));

CREATE POLICY profiles_update_self ON public.profiles
    FOR UPDATE TO authenticated
    USING (id = (SELECT auth.uid()))
    WITH CHECK (id = (SELECT auth.uid()));

-- 2. law_firms (INSERT via FastAPI atomic bootstrap only)
CREATE POLICY law_firms_select_member ON public.law_firms
    FOR SELECT TO authenticated
    USING (private.is_firm_member(id));

CREATE POLICY law_firms_update_admin ON public.law_firms
    FOR UPDATE TO authenticated
    USING (private.has_firm_role(id, ARRAY['owner', 'admin']))
    WITH CHECK (private.has_firm_role(id, ARRAY['owner', 'admin']));

CREATE POLICY law_firms_delete_owner ON public.law_firms
    FOR DELETE TO authenticated
    USING (private.has_firm_role(id, ARRAY['owner']));

-- 3. firm_memberships (strict owner vs admin separation)
CREATE POLICY firm_memberships_select ON public.firm_memberships
    FOR SELECT TO authenticated
    USING (private.is_firm_member(firm_id) OR user_id = (SELECT auth.uid()));

CREATE POLICY firm_memberships_insert_owner ON public.firm_memberships
    FOR INSERT TO authenticated
    WITH CHECK (
        NOT private.is_workspace_personal(firm_id)
        AND private.has_firm_role(firm_id, ARRAY['owner'])
        AND role IN ('admin', 'lawyer', 'paralegal', 'viewer')
    );

CREATE POLICY firm_memberships_insert_admin ON public.firm_memberships
    FOR INSERT TO authenticated
    WITH CHECK (
        NOT private.is_workspace_personal(firm_id)
        AND private.has_firm_role(firm_id, ARRAY['admin'])
        AND role IN ('lawyer', 'paralegal', 'viewer')
    );

CREATE POLICY firm_memberships_update_owner ON public.firm_memberships
    FOR UPDATE TO authenticated
    USING (
        private.has_firm_role(firm_id, ARRAY['owner'])
        AND role <> 'owner'
    )
    WITH CHECK (
        private.has_firm_role(firm_id, ARRAY['owner'])
        AND role IN ('admin', 'lawyer', 'paralegal', 'viewer')
    );

CREATE POLICY firm_memberships_update_admin ON public.firm_memberships
    FOR UPDATE TO authenticated
    USING (
        private.has_firm_role(firm_id, ARRAY['admin'])
        AND role IN ('lawyer', 'paralegal', 'viewer')
    )
    WITH CHECK (
        private.has_firm_role(firm_id, ARRAY['admin'])
        AND role IN ('lawyer', 'paralegal', 'viewer')
    );

CREATE POLICY firm_memberships_delete ON public.firm_memberships
    FOR DELETE TO authenticated
    USING (
        (private.has_firm_role(firm_id, ARRAY['owner']) AND role <> 'owner')
        OR (private.has_firm_role(firm_id, ARRAY['admin']) AND role IN ('lawyer', 'paralegal', 'viewer'))
        OR (user_id = (SELECT auth.uid()) AND role <> 'owner')
    );

-- 4. clients
CREATE POLICY clients_select ON public.clients
    FOR SELECT TO authenticated
    USING (private.is_firm_member(firm_id));

CREATE POLICY clients_insert ON public.clients
    FOR INSERT TO authenticated
    WITH CHECK (
        private.has_firm_role(firm_id, ARRAY['owner', 'admin', 'lawyer', 'paralegal'])
        AND owner_user_id = (SELECT auth.uid())
    );

CREATE POLICY clients_update ON public.clients
    FOR UPDATE TO authenticated
    USING (private.has_firm_role(firm_id, ARRAY['owner', 'admin', 'lawyer', 'paralegal']))
    WITH CHECK (private.has_firm_role(firm_id, ARRAY['owner', 'admin', 'lawyer', 'paralegal']));

CREATE POLICY clients_delete ON public.clients
    FOR DELETE TO authenticated
    USING (private.has_firm_role(firm_id, ARRAY['owner', 'admin']));

-- 5. cases (private cases hidden even from firm owner/admin)
CREATE POLICY cases_select ON public.cases
    FOR SELECT TO authenticated
    USING (
        private.is_firm_member(firm_id)
        AND (
            visibility = 'firm'
            OR owner_user_id = (SELECT auth.uid())
            OR assigned_lawyer_id = (SELECT auth.uid())
        )
    );

CREATE POLICY cases_insert ON public.cases
    FOR INSERT TO authenticated
    WITH CHECK (
        private.has_firm_role(firm_id, ARRAY['owner', 'admin', 'lawyer', 'paralegal'])
        AND owner_user_id = (SELECT auth.uid())
    );

CREATE POLICY cases_update ON public.cases
    FOR UPDATE TO authenticated
    USING (private.can_manage_case(firm_id, id))
    WITH CHECK (private.can_manage_case(firm_id, id));

CREATE POLICY cases_delete ON public.cases
    FOR DELETE TO authenticated
    USING (
        private.can_access_case(firm_id, id)
        AND (
            private.has_firm_role(firm_id, ARRAY['owner', 'admin'])
            OR (owner_user_id = (SELECT auth.uid()) AND private.has_firm_role(firm_id, ARRAY['lawyer']))
        )
    );

-- 6. case_parties
CREATE POLICY case_parties_select ON public.case_parties
    FOR SELECT TO authenticated
    USING (private.can_access_case(firm_id, case_id));

CREATE POLICY case_parties_insert ON public.case_parties
    FOR INSERT TO authenticated
    WITH CHECK (private.can_manage_case(firm_id, case_id));

CREATE POLICY case_parties_update ON public.case_parties
    FOR UPDATE TO authenticated
    USING (private.can_manage_case(firm_id, case_id))
    WITH CHECK (private.can_manage_case(firm_id, case_id));

CREATE POLICY case_parties_delete ON public.case_parties
    FOR DELETE TO authenticated
    USING (private.can_manage_case(firm_id, case_id));

-- 7. case_events
CREATE POLICY case_events_select ON public.case_events
    FOR SELECT TO authenticated
    USING (
        private.can_access_case(firm_id, case_id)
        AND (visibility = 'firm' OR created_by = (SELECT auth.uid()))
    );

CREATE POLICY case_events_insert ON public.case_events
    FOR INSERT TO authenticated
    WITH CHECK (
        private.can_manage_case(firm_id, case_id)
        AND created_by = (SELECT auth.uid())
    );

CREATE POLICY case_events_update ON public.case_events
    FOR UPDATE TO authenticated
    USING (
        private.can_manage_case(firm_id, case_id)
        AND (visibility = 'firm' OR created_by = (SELECT auth.uid()))
    )
    WITH CHECK (
        private.can_manage_case(firm_id, case_id)
        AND (visibility = 'firm' OR created_by = (SELECT auth.uid()))
    );

CREATE POLICY case_events_delete ON public.case_events
    FOR DELETE TO authenticated
    USING (
        private.can_access_case(firm_id, case_id)
        AND (visibility = 'firm' OR created_by = (SELECT auth.uid()))
        AND (private.has_firm_role(firm_id, ARRAY['owner', 'admin']) OR created_by = (SELECT auth.uid()))
    );

-- 8. case_documents (INSERT via FastAPI-mediated upload only)
CREATE POLICY case_documents_select ON public.case_documents
    FOR SELECT TO authenticated
    USING (
        private.can_access_case(firm_id, case_id)
        AND (visibility = 'firm' OR uploaded_by = (SELECT auth.uid()))
    );

CREATE POLICY case_documents_update ON public.case_documents
    FOR UPDATE TO authenticated
    USING (
        private.can_manage_case(firm_id, case_id)
        AND (visibility = 'firm' OR uploaded_by = (SELECT auth.uid()))
        AND (private.has_firm_role(firm_id, ARRAY['owner', 'admin', 'lawyer']) OR uploaded_by = (SELECT auth.uid()))
    )
    WITH CHECK (
        private.can_manage_case(firm_id, case_id)
        AND (visibility = 'firm' OR uploaded_by = (SELECT auth.uid()))
        AND (private.has_firm_role(firm_id, ARRAY['owner', 'admin', 'lawyer']) OR uploaded_by = (SELECT auth.uid()))
    );

CREATE POLICY case_documents_delete ON public.case_documents
    FOR DELETE TO authenticated
    USING (
        private.can_access_case(firm_id, case_id)
        AND (visibility = 'firm' OR uploaded_by = (SELECT auth.uid()))
        AND (private.has_firm_role(firm_id, ARRAY['owner', 'admin']) OR uploaded_by = (SELECT auth.uid()))
    );

-- 9. document_analyses
CREATE POLICY document_analyses_select ON public.document_analyses
    FOR SELECT TO authenticated
    USING (private.can_access_document(firm_id, document_id));

CREATE POLICY document_analyses_delete ON public.document_analyses
    FOR DELETE TO authenticated
    USING (
        private.can_access_document(firm_id, document_id)
        AND private.has_firm_role(firm_id, ARRAY['owner', 'admin'])
    );

-- 10. extracted_entities
CREATE POLICY extracted_entities_select ON public.extracted_entities
    FOR SELECT TO authenticated
    USING (private.can_access_document(firm_id, document_id));

CREATE POLICY extracted_entities_update ON public.extracted_entities
    FOR UPDATE TO authenticated
    USING (
        private.can_access_document(firm_id, document_id)
        AND private.can_manage_case(firm_id, case_id)
    )
    WITH CHECK (
        private.can_access_document(firm_id, document_id)
        AND private.can_manage_case(firm_id, case_id)
        AND (verified_by = (SELECT auth.uid()) OR (verified_by IS NULL AND verified_at IS NULL))
    );

CREATE POLICY extracted_entities_delete ON public.extracted_entities
    FOR DELETE TO authenticated
    USING (
        private.can_access_document(firm_id, document_id)
        AND private.has_firm_role(firm_id, ARRAY['owner', 'admin'])
    );

-- 11. document_chunks (SELECT only; derived index)
CREATE POLICY document_chunks_select ON public.document_chunks
    FOR SELECT TO authenticated
    USING (private.can_access_document(firm_id, document_id));

-- 12. hearings
CREATE POLICY hearings_select ON public.hearings
    FOR SELECT TO authenticated
    USING (private.can_access_case(firm_id, case_id));

CREATE POLICY hearings_insert ON public.hearings
    FOR INSERT TO authenticated
    WITH CHECK (private.can_manage_case(firm_id, case_id));

CREATE POLICY hearings_update ON public.hearings
    FOR UPDATE TO authenticated
    USING (private.can_manage_case(firm_id, case_id))
    WITH CHECK (private.can_manage_case(firm_id, case_id));

CREATE POLICY hearings_delete ON public.hearings
    FOR DELETE TO authenticated
    USING (
        private.can_access_case(firm_id, case_id)
        AND (
            private.has_firm_role(firm_id, ARRAY['owner', 'admin'])
            OR (private.has_firm_role(firm_id, ARRAY['lawyer']) AND private.can_manage_case(firm_id, case_id))
        )
    );

-- 13. tasks
CREATE POLICY tasks_select ON public.tasks
    FOR SELECT TO authenticated
    USING (
        private.is_firm_member(firm_id)
        AND (case_id IS NULL OR private.can_access_case(firm_id, case_id))
        AND (
            hearing_id IS NULL
            OR EXISTS (
                SELECT 1 FROM public.hearings h
                WHERE h.firm_id = tasks.firm_id
                  AND h.id = tasks.hearing_id
                  AND private.can_access_case(h.firm_id, h.case_id)
            )
        )
        AND (visibility = 'firm' OR created_by = (SELECT auth.uid()) OR assigned_to = (SELECT auth.uid()))
    );

CREATE POLICY tasks_insert ON public.tasks
    FOR INSERT TO authenticated
    WITH CHECK (
        private.has_firm_role(firm_id, ARRAY['owner', 'admin', 'lawyer', 'paralegal'])
        AND created_by = (SELECT auth.uid())
        AND (case_id IS NULL OR private.can_manage_case(firm_id, case_id))
        AND (
            hearing_id IS NULL
            OR EXISTS (
                SELECT 1 FROM public.hearings h
                WHERE h.firm_id = tasks.firm_id
                  AND h.id = tasks.hearing_id
                  AND private.can_manage_case(h.firm_id, h.case_id)
            )
        )
    );

CREATE POLICY tasks_update ON public.tasks
    FOR UPDATE TO authenticated
    USING (
        private.has_firm_role(firm_id, ARRAY['owner', 'admin', 'lawyer', 'paralegal'])
        AND (case_id IS NULL OR private.can_access_case(firm_id, case_id))
        AND (visibility = 'firm' OR created_by = (SELECT auth.uid()) OR assigned_to = (SELECT auth.uid()))
    )
    WITH CHECK (
        private.has_firm_role(firm_id, ARRAY['owner', 'admin', 'lawyer', 'paralegal'])
        AND (case_id IS NULL OR private.can_manage_case(firm_id, case_id))
        AND (
            hearing_id IS NULL
            OR EXISTS (
                SELECT 1 FROM public.hearings h
                WHERE h.firm_id = tasks.firm_id
                  AND h.id = tasks.hearing_id
                  AND private.can_manage_case(h.firm_id, h.case_id)
            )
        )
        AND (visibility = 'firm' OR created_by = (SELECT auth.uid()) OR assigned_to = (SELECT auth.uid()))
    );

CREATE POLICY tasks_delete ON public.tasks
    FOR DELETE TO authenticated
    USING (
        (case_id IS NULL OR private.can_access_case(firm_id, case_id))
        AND (visibility = 'firm' OR created_by = (SELECT auth.uid()) OR assigned_to = (SELECT auth.uid()))
        AND (private.has_firm_role(firm_id, ARRAY['owner', 'admin']) OR created_by = (SELECT auth.uid()))
    );

-- 14. reminders
CREATE POLICY reminders_select ON public.reminders
    FOR SELECT TO authenticated
    USING (private.is_firm_member(firm_id) AND user_id = (SELECT auth.uid()));

CREATE POLICY reminders_insert ON public.reminders
    FOR INSERT TO authenticated
    WITH CHECK (
        private.is_firm_member(firm_id)
        AND user_id = (SELECT auth.uid())
        AND (case_id IS NULL OR private.can_access_case(firm_id, case_id))
        AND (
            hearing_id IS NULL
            OR EXISTS (
                SELECT 1 FROM public.hearings h
                WHERE h.firm_id = reminders.firm_id
                  AND h.id = reminders.hearing_id
                  AND private.can_access_case(h.firm_id, h.case_id)
            )
        )
        AND (
            task_id IS NULL
            OR EXISTS (
                SELECT 1 FROM public.tasks t
                WHERE t.firm_id = reminders.firm_id
                  AND t.id = reminders.task_id
                  AND (t.case_id IS NULL OR private.can_access_case(t.firm_id, t.case_id))
                  AND (t.visibility = 'firm' OR t.created_by = (SELECT auth.uid()) OR t.assigned_to = (SELECT auth.uid()))
            )
        )
    );

CREATE POLICY reminders_update ON public.reminders
    FOR UPDATE TO authenticated
    USING (private.is_firm_member(firm_id) AND user_id = (SELECT auth.uid()))
    WITH CHECK (private.is_firm_member(firm_id) AND user_id = (SELECT auth.uid()));

CREATE POLICY reminders_delete ON public.reminders
    FOR DELETE TO authenticated
    USING (private.is_firm_member(firm_id) AND user_id = (SELECT auth.uid()));

-- 15. legal_sources (firm_id IS NULL = global read-only)
CREATE POLICY legal_sources_select ON public.legal_sources
    FOR SELECT TO authenticated
    USING (firm_id IS NULL OR private.is_firm_member(firm_id));

CREATE POLICY legal_sources_insert ON public.legal_sources
    FOR INSERT TO authenticated
    WITH CHECK (firm_id IS NOT NULL AND private.has_firm_role(firm_id, ARRAY['owner', 'admin']));

CREATE POLICY legal_sources_update ON public.legal_sources
    FOR UPDATE TO authenticated
    USING (firm_id IS NOT NULL AND private.has_firm_role(firm_id, ARRAY['owner', 'admin']))
    WITH CHECK (firm_id IS NOT NULL AND private.has_firm_role(firm_id, ARRAY['owner', 'admin']));

CREATE POLICY legal_sources_delete ON public.legal_sources
    FOR DELETE TO authenticated
    USING (firm_id IS NOT NULL AND private.has_firm_role(firm_id, ARRAY['owner', 'admin']));

-- 16. legal_documents
CREATE POLICY legal_documents_select ON public.legal_documents
    FOR SELECT TO authenticated
    USING (firm_id IS NULL OR private.is_firm_member(firm_id));

CREATE POLICY legal_documents_insert_metadata ON public.legal_documents
    FOR INSERT TO authenticated
    WITH CHECK (
        firm_id IS NOT NULL
        AND storage_path IS NULL
        AND private.has_firm_role(firm_id, ARRAY['owner', 'admin', 'lawyer'])
    );

CREATE POLICY legal_documents_update ON public.legal_documents
    FOR UPDATE TO authenticated
    USING (firm_id IS NOT NULL AND private.has_firm_role(firm_id, ARRAY['owner', 'admin']))
    WITH CHECK (firm_id IS NOT NULL AND private.has_firm_role(firm_id, ARRAY['owner', 'admin']));

CREATE POLICY legal_documents_delete ON public.legal_documents
    FOR DELETE TO authenticated
    USING (firm_id IS NOT NULL AND private.has_firm_role(firm_id, ARRAY['owner', 'admin']));

-- 17. legal_document_chunks (SELECT only)
CREATE POLICY legal_document_chunks_select ON public.legal_document_chunks
    FOR SELECT TO authenticated
    USING (firm_id IS NULL OR private.is_firm_member(firm_id));

-- 18. legal_research_sessions
CREATE POLICY research_sessions_select ON public.legal_research_sessions
    FOR SELECT TO authenticated
    USING (
        private.is_firm_member(firm_id)
        AND (case_id IS NULL OR private.can_access_case(firm_id, case_id))
        AND (visibility = 'firm' OR owner_user_id = (SELECT auth.uid()))
    );

CREATE POLICY research_sessions_insert ON public.legal_research_sessions
    FOR INSERT TO authenticated
    WITH CHECK (
        private.has_firm_role(firm_id, ARRAY['owner', 'admin', 'lawyer', 'paralegal'])
        AND owner_user_id = (SELECT auth.uid())
        AND (case_id IS NULL OR private.can_access_case(firm_id, case_id))
    );

CREATE POLICY research_sessions_update ON public.legal_research_sessions
    FOR UPDATE TO authenticated
    USING (
        private.can_access_research_session(firm_id, id)
        AND (
            owner_user_id = (SELECT auth.uid())
            OR (visibility = 'firm' AND private.has_firm_role(firm_id, ARRAY['owner', 'admin']))
        )
    )
    WITH CHECK (
        private.is_firm_member(firm_id)
        AND (case_id IS NULL OR private.can_access_case(firm_id, case_id))
        AND (
            owner_user_id = (SELECT auth.uid())
            OR (visibility = 'firm' AND private.has_firm_role(firm_id, ARRAY['owner', 'admin']))
        )
    );

CREATE POLICY research_sessions_delete ON public.legal_research_sessions
    FOR DELETE TO authenticated
    USING (
        private.can_access_research_session(firm_id, id)
        AND (
            owner_user_id = (SELECT auth.uid())
            OR (visibility = 'firm' AND private.has_firm_role(firm_id, ARRAY['owner', 'admin']))
        )
    );

-- 19. legal_research_results (SELECT only)
CREATE POLICY research_results_select ON public.legal_research_results
    FOR SELECT TO authenticated
    USING (
        private.can_access_research_session(firm_id, session_id)
        AND (case_document_id IS NULL OR private.can_access_document(firm_id, case_document_id))
    );

-- 20. citations
CREATE POLICY citations_select ON public.citations
    FOR SELECT TO authenticated
    USING (
        private.is_firm_member(firm_id)
        AND (case_id IS NULL OR private.can_access_case(firm_id, case_id))
        AND (session_id IS NULL OR private.can_access_research_session(firm_id, session_id))
        AND (case_document_id IS NULL OR private.can_access_document(firm_id, case_document_id))
        AND (analysis_id IS NULL OR private.can_access_analysis(firm_id, analysis_id))
    );

CREATE POLICY citations_insert ON public.citations
    FOR INSERT TO authenticated
    WITH CHECK (
        private.has_firm_role(firm_id, ARRAY['owner', 'admin', 'lawyer', 'paralegal'])
        AND (case_id IS NULL OR private.can_manage_case(firm_id, case_id))
        AND (session_id IS NULL OR private.can_access_research_session(firm_id, session_id))
        AND (case_document_id IS NULL OR private.can_access_document(firm_id, case_document_id))
        AND (analysis_id IS NULL OR private.can_access_analysis(firm_id, analysis_id))
    );

CREATE POLICY citations_update ON public.citations
    FOR UPDATE TO authenticated
    USING (
        private.has_firm_role(firm_id, ARRAY['owner', 'admin', 'lawyer'])
        AND (case_id IS NULL OR private.can_access_case(firm_id, case_id))
        AND (session_id IS NULL OR private.can_access_research_session(firm_id, session_id))
        AND (case_document_id IS NULL OR private.can_access_document(firm_id, case_document_id))
        AND (analysis_id IS NULL OR private.can_access_analysis(firm_id, analysis_id))
    )
    WITH CHECK (
        private.has_firm_role(firm_id, ARRAY['owner', 'admin', 'lawyer'])
        AND (case_id IS NULL OR private.can_access_case(firm_id, case_id))
        AND (session_id IS NULL OR private.can_access_research_session(firm_id, session_id))
        AND (case_document_id IS NULL OR private.can_access_document(firm_id, case_document_id))
        AND (analysis_id IS NULL OR private.can_access_analysis(firm_id, analysis_id))
    );

CREATE POLICY citations_delete ON public.citations
    FOR DELETE TO authenticated
    USING (
        (case_id IS NULL OR private.can_access_case(firm_id, case_id))
        AND (session_id IS NULL OR private.can_access_research_session(firm_id, session_id))
        AND (case_document_id IS NULL OR private.can_access_document(firm_id, case_document_id))
        AND (analysis_id IS NULL OR private.can_access_analysis(firm_id, analysis_id))
        AND (private.has_firm_role(firm_id, ARRAY['owner', 'admin']) OR created_by = (SELECT auth.uid()))
    );

-- 21. agent_runs (SELECT only; orchestrator writes)
CREATE POLICY agent_runs_select ON public.agent_runs
    FOR SELECT TO authenticated
    USING (private.can_access_agent_run(firm_id, id));

-- 22. agent_steps (SELECT only)
CREATE POLICY agent_steps_select ON public.agent_steps
    FOR SELECT TO authenticated
    USING (private.can_access_agent_run(firm_id, run_id));

-- 23. agent_tool_calls (SELECT only)
CREATE POLICY agent_tool_calls_select ON public.agent_tool_calls
    FOR SELECT TO authenticated
    USING (private.can_access_agent_run(firm_id, run_id));

-- 24. agent_approvals (SELECT only; transitions routed through FastAPI + DB trigger)
CREATE POLICY agent_approvals_select ON public.agent_approvals
    FOR SELECT TO authenticated
    USING (
        private.can_access_agent_run(firm_id, run_id)
        AND (
            requested_by = (SELECT auth.uid())
            OR approver_user_id = (SELECT auth.uid())
            OR private.has_firm_role(firm_id, ARRAY['owner', 'admin'])
        )
    );

-- 25. agent_execution_logs (SELECT only; append-only)
CREATE POLICY agent_execution_logs_select ON public.agent_execution_logs
    FOR SELECT TO authenticated
    USING (private.can_access_agent_run(firm_id, run_id));

-- 26. generated_reports (INSERT/UPDATE via FastAPI only)
CREATE POLICY generated_reports_select ON public.generated_reports
    FOR SELECT TO authenticated
    USING (
        private.is_firm_member(firm_id)
        AND (case_id IS NULL OR private.can_access_case(firm_id, case_id))
        AND (visibility = 'firm' OR generated_by = (SELECT auth.uid()))
        AND (
            report_type <> 'firm_activity'
            OR private.has_firm_role(firm_id, ARRAY['owner', 'admin'])
            OR generated_by = (SELECT auth.uid())
        )
    );

CREATE POLICY generated_reports_delete ON public.generated_reports
    FOR DELETE TO authenticated
    USING (
        private.is_firm_member(firm_id)
        AND (case_id IS NULL OR private.can_access_case(firm_id, case_id))
        AND (visibility = 'firm' OR generated_by = (SELECT auth.uid()))
        AND (
            report_type <> 'firm_activity'
            OR private.has_firm_role(firm_id, ARRAY['owner', 'admin'])
            OR generated_by = (SELECT auth.uid())
        )
        AND (private.has_firm_role(firm_id, ARRAY['owner', 'admin']) OR generated_by = (SELECT auth.uid()))
    );

-- 27. notifications (INSERT via backend only; UPDATE restricted to is_read, read_at)
CREATE POLICY notifications_select ON public.notifications
    FOR SELECT TO authenticated
    USING (private.is_firm_member(firm_id) AND user_id = (SELECT auth.uid()));

CREATE POLICY notifications_update ON public.notifications
    FOR UPDATE TO authenticated
    USING (private.is_firm_member(firm_id) AND user_id = (SELECT auth.uid()))
    WITH CHECK (private.is_firm_member(firm_id) AND user_id = (SELECT auth.uid()));

CREATE POLICY notifications_delete ON public.notifications
    FOR DELETE TO authenticated
    USING (private.is_firm_member(firm_id) AND user_id = (SELECT auth.uid()));

-- 28. subscriptions (owner/admin read only; backend writes)
CREATE POLICY subscriptions_select ON public.subscriptions
    FOR SELECT TO authenticated
    USING (private.has_firm_role(firm_id, ARRAY['owner', 'admin']));

-- 29. usage_records (owner/admin read only; append-only via backend)
CREATE POLICY usage_records_select ON public.usage_records
    FOR SELECT TO authenticated
    USING (private.has_firm_role(firm_id, ARRAY['owner', 'admin']));
