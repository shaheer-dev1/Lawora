-- =============================================================================
-- 0004_hearings_tasks_reminders.sql
-- Module 4: hearings, tasks, reminders.
-- =============================================================================

CREATE TABLE public.hearings (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id            UUID NOT NULL,
    case_id            UUID NOT NULL,
    created_by         UUID
        CONSTRAINT fk_hearings_created_by REFERENCES public.profiles(id) ON DELETE SET NULL,
    assigned_lawyer_id UUID
        CONSTRAINT fk_hearings_assigned_lawyer REFERENCES public.profiles(id) ON DELETE SET NULL,
    title              TEXT NOT NULL,
    hearing_type       TEXT NOT NULL DEFAULT 'general',
    court_name         TEXT,
    courtroom          TEXT,
    judge_name         TEXT,
    scheduled_at       TIMESTAMPTZ NOT NULL,
    end_at             TIMESTAMPTZ,
    status             TEXT NOT NULL DEFAULT 'scheduled'
        CONSTRAINT ck_hearings_status
        CHECK (status IN ('scheduled', 'adjourned', 'completed', 'cancelled')),
    outcome_summary    TEXT,
    next_hearing_at    TIMESTAMPTZ,
    source_event_id    UUID,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_hearings_firm_id UNIQUE (firm_id, id),
    CONSTRAINT ck_hearings_end_after_start
        CHECK (end_at IS NULL OR end_at >= scheduled_at),
    CONSTRAINT fk_hearings_case
        FOREIGN KEY (firm_id, case_id)
        REFERENCES public.cases (firm_id, id)
        ON DELETE CASCADE,
    CONSTRAINT fk_hearings_source_event
        FOREIGN KEY (firm_id, source_event_id)
        REFERENCES public.case_events (firm_id, id)
        ON DELETE SET NULL (source_event_id)
);

CREATE INDEX idx_hearings_firm_scheduled
    ON public.hearings (firm_id, scheduled_at)
    WHERE status = 'scheduled';

CREATE INDEX idx_hearings_case
    ON public.hearings (firm_id, case_id, scheduled_at DESC);

CREATE TABLE public.tasks (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id      UUID NOT NULL,
    case_id      UUID,
    hearing_id   UUID,
    created_by   UUID NOT NULL
        CONSTRAINT fk_tasks_created_by REFERENCES public.profiles(id) ON DELETE RESTRICT,
    assigned_to  UUID
        CONSTRAINT fk_tasks_assigned_to REFERENCES public.profiles(id) ON DELETE SET NULL,
    title        TEXT NOT NULL,
    description  TEXT,
    status       TEXT NOT NULL DEFAULT 'todo'
        CONSTRAINT ck_tasks_status
        CHECK (status IN ('todo', 'in_progress', 'blocked', 'done', 'cancelled')),
    priority     TEXT NOT NULL DEFAULT 'medium'
        CONSTRAINT ck_tasks_priority
        CHECK (priority IN ('low', 'medium', 'high', 'urgent')),
    due_at       TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    visibility   TEXT NOT NULL DEFAULT 'firm'
        CONSTRAINT ck_tasks_visibility CHECK (visibility IN ('firm', 'private')),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_tasks_firm_id UNIQUE (firm_id, id),
    CONSTRAINT fk_tasks_firm
        FOREIGN KEY (firm_id)
        REFERENCES public.law_firms (id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_tasks_case
        FOREIGN KEY (firm_id, case_id)
        REFERENCES public.cases (firm_id, id)
        ON DELETE CASCADE,
    CONSTRAINT fk_tasks_hearing
        FOREIGN KEY (firm_id, hearing_id)
        REFERENCES public.hearings (firm_id, id)
        ON DELETE SET NULL (hearing_id)
);

CREATE INDEX idx_tasks_assigned_due
    ON public.tasks (firm_id, assigned_to, due_at)
    WHERE status IN ('todo', 'in_progress', 'blocked');

CREATE INDEX idx_tasks_case ON public.tasks (firm_id, case_id);

CREATE TABLE public.reminders (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id         UUID NOT NULL
        CONSTRAINT fk_reminders_firm REFERENCES public.law_firms(id) ON DELETE CASCADE,
    user_id         UUID NOT NULL
        CONSTRAINT fk_reminders_user REFERENCES public.profiles(id) ON DELETE CASCADE,
    case_id         UUID,
    hearing_id      UUID,
    task_id         UUID,
    title           TEXT NOT NULL,
    remind_at       TIMESTAMPTZ NOT NULL,
    channel         TEXT NOT NULL DEFAULT 'in_app'
        CONSTRAINT ck_reminders_channel CHECK (channel IN ('in_app', 'push', 'email')),
    status          TEXT NOT NULL DEFAULT 'pending'
        CONSTRAINT ck_reminders_status
        CHECK (status IN ('pending', 'sent', 'dismissed', 'failed', 'cancelled')),
    sent_at         TIMESTAMPTZ,
    acknowledged_at TIMESTAMPTZ,
    idempotency_key TEXT
        CONSTRAINT uq_reminders_idempotency UNIQUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_reminders_firm_id UNIQUE (firm_id, id),
    CONSTRAINT fk_reminders_case
        FOREIGN KEY (firm_id, case_id)
        REFERENCES public.cases (firm_id, id)
        ON DELETE CASCADE,
    CONSTRAINT fk_reminders_hearing
        FOREIGN KEY (firm_id, hearing_id)
        REFERENCES public.hearings (firm_id, id)
        ON DELETE CASCADE,
    CONSTRAINT fk_reminders_task
        FOREIGN KEY (firm_id, task_id)
        REFERENCES public.tasks (firm_id, id)
        ON DELETE CASCADE
);

CREATE INDEX idx_reminders_due
    ON public.reminders (remind_at)
    WHERE status = 'pending';

CREATE INDEX idx_reminders_user
    ON public.reminders (user_id, status, remind_at);

CREATE TRIGGER trg_hearings_updated_at
    BEFORE UPDATE ON public.hearings
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();

CREATE TRIGGER trg_tasks_updated_at
    BEFORE UPDATE ON public.tasks
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();

CREATE TRIGGER trg_reminders_updated_at
    BEFORE UPDATE ON public.reminders
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();
