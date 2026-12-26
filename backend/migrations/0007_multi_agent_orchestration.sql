-- =============================================================================
-- 0007_multi_agent_orchestration.sql
-- Module 7: agent_runs, agent_steps, agent_tool_calls, agent_approvals,
--           agent_execution_logs (append-only).
-- =============================================================================

CREATE TABLE public.agent_runs (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id             UUID NOT NULL
        CONSTRAINT fk_agent_runs_firm REFERENCES public.law_firms(id) ON DELETE CASCADE,
    case_id             UUID,
    initiated_by        UUID NOT NULL
        CONSTRAINT fk_agent_runs_initiated_by REFERENCES public.profiles(id) ON DELETE RESTRICT,
    research_session_id UUID,
    parent_run_id       UUID,
    workflow_name       TEXT NOT NULL,
    agent_name          TEXT NOT NULL,
    status              TEXT NOT NULL DEFAULT 'queued'
        CONSTRAINT ck_agent_runs_status CHECK (status IN (
            'queued', 'running', 'awaiting_approval',
            'completed', 'failed', 'cancelled'
        )),
    input_payload       JSONB NOT NULL DEFAULT '{}'::jsonb,
    output_payload      JSONB NOT NULL DEFAULT '{}'::jsonb,
    provider            TEXT,
    model_name          TEXT,
    total_input_tokens  INTEGER NOT NULL DEFAULT 0
        CONSTRAINT ck_agent_runs_in_tokens CHECK (total_input_tokens >= 0),
    total_output_tokens INTEGER NOT NULL DEFAULT 0
        CONSTRAINT ck_agent_runs_out_tokens CHECK (total_output_tokens >= 0),
    estimated_cost_usd  NUMERIC(12, 6) NOT NULL DEFAULT 0
        CONSTRAINT ck_agent_runs_cost CHECK (estimated_cost_usd >= 0),
    error_message       TEXT,
    started_at          TIMESTAMPTZ,
    completed_at        TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_agent_runs_firm_id UNIQUE (firm_id, id),
    CONSTRAINT fk_agent_runs_case
        FOREIGN KEY (firm_id, case_id)
        REFERENCES public.cases (firm_id, id)
        ON DELETE SET NULL (case_id),
    CONSTRAINT fk_agent_runs_research_session
        FOREIGN KEY (firm_id, research_session_id)
        REFERENCES public.legal_research_sessions (firm_id, id)
        ON DELETE SET NULL (research_session_id),
    CONSTRAINT fk_agent_runs_parent
        FOREIGN KEY (firm_id, parent_run_id)
        REFERENCES public.agent_runs (firm_id, id)
        ON DELETE SET NULL (parent_run_id)
);

CREATE INDEX idx_agent_runs_firm_created
    ON public.agent_runs (firm_id, created_at DESC);

CREATE INDEX idx_agent_runs_session
    ON public.agent_runs (firm_id, research_session_id, created_at DESC);

CREATE INDEX idx_agent_runs_status
    ON public.agent_runs (status)
    WHERE status IN ('queued', 'running', 'awaiting_approval');

CREATE TABLE public.agent_steps (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id        UUID NOT NULL,
    run_id         UUID NOT NULL,
    step_index     INTEGER NOT NULL
        CONSTRAINT ck_agent_steps_index CHECK (step_index >= 0),
    step_name      TEXT NOT NULL,
    agent_name     TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'pending'
        CONSTRAINT ck_agent_steps_status
        CHECK (status IN ('pending', 'running', 'completed', 'failed', 'skipped')),
    input_summary  JSONB NOT NULL DEFAULT '{}'::jsonb,
    output_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    started_at     TIMESTAMPTZ,
    completed_at   TIMESTAMPTZ,
    duration_ms    INTEGER
        CONSTRAINT ck_agent_steps_duration CHECK (duration_ms IS NULL OR duration_ms >= 0),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_agent_steps_firm_id UNIQUE (firm_id, id),
    CONSTRAINT uq_agent_steps_run_index UNIQUE (run_id, step_index),
    CONSTRAINT fk_agent_steps_run
        FOREIGN KEY (firm_id, run_id)
        REFERENCES public.agent_runs (firm_id, id)
        ON DELETE CASCADE
);

CREATE TABLE public.agent_tool_calls (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id             UUID NOT NULL,
    run_id              UUID NOT NULL,
    step_id             UUID,
    tool_name           TEXT NOT NULL,
    tool_args           JSONB NOT NULL DEFAULT '{}'::jsonb,
    tool_result_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    status              TEXT NOT NULL DEFAULT 'pending'
        CONSTRAINT ck_agent_tool_calls_status
        CHECK (status IN ('pending', 'succeeded', 'failed', 'blocked', 'rejected')),
    duration_ms         INTEGER
        CONSTRAINT ck_agent_tool_calls_duration CHECK (duration_ms IS NULL OR duration_ms >= 0),
    error_message       TEXT,
    called_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_agent_tool_calls_firm_id UNIQUE (firm_id, id),
    CONSTRAINT fk_agent_tool_calls_run
        FOREIGN KEY (firm_id, run_id)
        REFERENCES public.agent_runs (firm_id, id)
        ON DELETE CASCADE,
    CONSTRAINT fk_agent_tool_calls_step
        FOREIGN KEY (firm_id, step_id)
        REFERENCES public.agent_steps (firm_id, id)
        ON DELETE SET NULL (step_id)
);

CREATE INDEX idx_agent_tool_calls_run
    ON public.agent_tool_calls (firm_id, run_id, called_at);

CREATE TABLE public.agent_approvals (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id          UUID NOT NULL,
    run_id           UUID NOT NULL,
    step_id          UUID,
    tool_call_id     UUID,
    requested_by     UUID NOT NULL
        CONSTRAINT fk_agent_approvals_requested_by REFERENCES public.profiles(id) ON DELETE RESTRICT,
    approver_user_id UUID
        CONSTRAINT fk_agent_approvals_approver REFERENCES public.profiles(id) ON DELETE SET NULL,
    action_type      TEXT NOT NULL,
    action_summary   TEXT NOT NULL,
    proposed_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    status           TEXT NOT NULL DEFAULT 'pending'
        CONSTRAINT ck_agent_approvals_status
        CHECK (status IN ('pending', 'approved', 'rejected', 'expired', 'cancelled')),
    decision_note    TEXT,
    decided_by       UUID
        CONSTRAINT fk_agent_approvals_decided_by REFERENCES public.profiles(id) ON DELETE SET NULL,
    decided_at       TIMESTAMPTZ,
    expires_at       TIMESTAMPTZ,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_agent_approvals_firm_id UNIQUE (firm_id, id),
    CONSTRAINT fk_agent_approvals_run
        FOREIGN KEY (firm_id, run_id)
        REFERENCES public.agent_runs (firm_id, id)
        ON DELETE CASCADE,
    CONSTRAINT fk_agent_approvals_step
        FOREIGN KEY (firm_id, step_id)
        REFERENCES public.agent_steps (firm_id, id)
        ON DELETE SET NULL (step_id),
    CONSTRAINT fk_agent_approvals_tool_call
        FOREIGN KEY (firm_id, tool_call_id)
        REFERENCES public.agent_tool_calls (firm_id, id)
        ON DELETE SET NULL (tool_call_id)
);

CREATE INDEX idx_agent_approvals_pending
    ON public.agent_approvals (firm_id, status, expires_at)
    WHERE status = 'pending';

CREATE TABLE public.agent_execution_logs (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id    UUID NOT NULL,
    run_id     UUID NOT NULL,
    step_id    UUID,
    log_level  TEXT NOT NULL
        CONSTRAINT ck_agent_exec_logs_level
        CHECK (log_level IN ('DEBUG', 'INFO', 'WARNING', 'ERROR')),
    event_type TEXT NOT NULL,
    message    TEXT NOT NULL,
    metadata   JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_agent_exec_logs_run
        FOREIGN KEY (firm_id, run_id)
        REFERENCES public.agent_runs (firm_id, id)
        ON DELETE CASCADE,
    CONSTRAINT fk_agent_exec_logs_step
        FOREIGN KEY (firm_id, step_id)
        REFERENCES public.agent_steps (firm_id, id)
        ON DELETE SET NULL (step_id)
);

CREATE INDEX idx_agent_exec_logs_run_time
    ON public.agent_execution_logs (firm_id, run_id, created_at);

CREATE TRIGGER trg_agent_runs_updated_at
    BEFORE UPDATE ON public.agent_runs
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();

CREATE TRIGGER trg_agent_steps_updated_at
    BEFORE UPDATE ON public.agent_steps
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();

CREATE TRIGGER trg_agent_approvals_updated_at
    BEFORE UPDATE ON public.agent_approvals
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();
