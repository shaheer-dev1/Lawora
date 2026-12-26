-- =============================================================================
-- 0009_reports_notifications_billing.sql
-- Module 8: generated_reports, notifications, subscriptions,
--           usage_records (append-only).
-- =============================================================================

CREATE TABLE public.generated_reports (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id         UUID NOT NULL
        CONSTRAINT fk_generated_reports_firm REFERENCES public.law_firms(id) ON DELETE RESTRICT,
    case_id         UUID,
    generated_by    UUID NOT NULL
        CONSTRAINT fk_generated_reports_user REFERENCES public.profiles(id) ON DELETE RESTRICT,
    agent_run_id    UUID,
    report_type     TEXT NOT NULL
        CONSTRAINT ck_generated_reports_type CHECK (report_type IN (
            'case_summary', 'hearing_digest', 'research_brief',
            'client_update', 'firm_activity', 'custom'
        )),
    title           TEXT NOT NULL,
    storage_bucket  TEXT NOT NULL DEFAULT 'generated-reports'
        CONSTRAINT ck_generated_reports_bucket CHECK (storage_bucket = 'generated-reports'),
    storage_path    TEXT NOT NULL
        CONSTRAINT uq_generated_reports_storage_path UNIQUE,
    mime_type       TEXT NOT NULL DEFAULT 'application/pdf',
    file_size_bytes BIGINT NOT NULL
        CONSTRAINT ck_generated_reports_size CHECK (file_size_bytes > 0),
    sha256_checksum TEXT,
    visibility      TEXT NOT NULL DEFAULT 'firm'
        CONSTRAINT ck_generated_reports_visibility CHECK (visibility IN ('firm', 'private')),
    expires_at      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- Never reference COALESCE(case_id, 'firm') here so ON DELETE SET NULL (case_id)
    -- cannot break when a linked case is deleted. Segment 2 is validated on INSERT.
    CONSTRAINT ck_generated_reports_storage_path_format CHECK (
        storage_path ~ '^[0-9a-f-]{36}/([0-9a-f-]{36}|firm)/[0-9a-f-]{36}\.pdf$'
        AND storage_path LIKE firm_id::text || '/%/' || id::text || '.pdf'
    ),
    CONSTRAINT fk_generated_reports_case
        FOREIGN KEY (firm_id, case_id)
        REFERENCES public.cases (firm_id, id)
        ON DELETE SET NULL (case_id),
    CONSTRAINT fk_generated_reports_agent_run
        FOREIGN KEY (firm_id, agent_run_id)
        REFERENCES public.agent_runs (firm_id, id)
        ON DELETE SET NULL (agent_run_id)
);

CREATE INDEX idx_generated_reports_firm
    ON public.generated_reports (firm_id, created_at DESC);

CREATE OR REPLACE FUNCTION private.enforce_generated_report_path()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    IF split_part(NEW.storage_path, '/', 2) <> COALESCE(NEW.case_id::text, 'firm') THEN
        RAISE EXCEPTION 'generated_reports.storage_path segment 2 must match case_id or ''firm''.'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION private.enforce_generated_report_path() FROM PUBLIC, anon;

CREATE TRIGGER trg_generated_reports_path_segment
    BEFORE INSERT ON public.generated_reports
    FOR EACH ROW EXECUTE FUNCTION private.enforce_generated_report_path();

CREATE TABLE public.notifications (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id           UUID NOT NULL
        CONSTRAINT fk_notifications_firm REFERENCES public.law_firms(id) ON DELETE CASCADE,
    user_id           UUID NOT NULL
        CONSTRAINT fk_notifications_user REFERENCES public.profiles(id) ON DELETE CASCADE,
    reminder_id       UUID,
    case_id           UUID,
    approval_id       UUID,
    notification_type TEXT NOT NULL,
    title             TEXT NOT NULL,
    body              TEXT NOT NULL,
    action_route      TEXT,
    is_read           BOOLEAN NOT NULL DEFAULT false,
    read_at           TIMESTAMPTZ,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_notifications_reminder
        FOREIGN KEY (firm_id, reminder_id)
        REFERENCES public.reminders (firm_id, id)
        ON DELETE SET NULL (reminder_id),
    CONSTRAINT fk_notifications_case
        FOREIGN KEY (firm_id, case_id)
        REFERENCES public.cases (firm_id, id)
        ON DELETE SET NULL (case_id),
    CONSTRAINT fk_notifications_approval
        FOREIGN KEY (firm_id, approval_id)
        REFERENCES public.agent_approvals (firm_id, id)
        ON DELETE SET NULL (approval_id)
);

CREATE INDEX idx_notifications_user_unread
    ON public.notifications (user_id, created_at DESC)
    WHERE NOT is_read;

CREATE INDEX idx_notifications_user_all
    ON public.notifications (user_id, created_at DESC);

CREATE TABLE public.subscriptions (
    id                       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id                  UUID NOT NULL
        CONSTRAINT uq_subscriptions_firm UNIQUE
        CONSTRAINT fk_subscriptions_firm REFERENCES public.law_firms(id) ON DELETE CASCADE,
    plan_code                TEXT NOT NULL DEFAULT 'free'
        CONSTRAINT ck_subscriptions_plan
        CHECK (plan_code IN ('free', 'solo', 'firm', 'enterprise')),
    status                   TEXT NOT NULL DEFAULT 'active'
        CONSTRAINT ck_subscriptions_status
        CHECK (status IN ('trialing', 'active', 'past_due', 'cancelled', 'expired')),
    billing_provider         TEXT,
    external_customer_id     TEXT,
    external_subscription_id TEXT
        CONSTRAINT uq_subscriptions_external UNIQUE,
    seat_limit               INTEGER NOT NULL DEFAULT 1
        CONSTRAINT ck_subscriptions_seats CHECK (seat_limit >= 1),
    storage_limit_bytes      BIGINT NOT NULL DEFAULT 524288000
        CONSTRAINT ck_subscriptions_storage CHECK (storage_limit_bytes >= 0),
    ai_token_limit_monthly   BIGINT NOT NULL DEFAULT 100000
        CONSTRAINT ck_subscriptions_ai_tokens CHECK (ai_token_limit_monthly >= 0),
    current_period_start     TIMESTAMPTZ,
    current_period_end       TIMESTAMPTZ,
    cancel_at_period_end     BOOLEAN NOT NULL DEFAULT false,
    created_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE public.usage_records (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id            UUID NOT NULL
        CONSTRAINT fk_usage_records_firm REFERENCES public.law_firms(id) ON DELETE RESTRICT,
    user_id            UUID
        CONSTRAINT fk_usage_records_user REFERENCES public.profiles(id) ON DELETE SET NULL,
    case_id            UUID,
    agent_run_id       UUID,
    metric_type        TEXT NOT NULL
        CONSTRAINT ck_usage_records_metric CHECK (metric_type IN (
            'ai_input_tokens', 'ai_output_tokens', 'ocr_pages',
            'embedding_tokens', 'storage_bytes_delta',
            'report_generated', 'research_query'
        )),
    quantity           BIGINT NOT NULL,
    unit               TEXT NOT NULL,
    provider           TEXT,
    model_name         TEXT,
    estimated_cost_usd NUMERIC(12, 6) NOT NULL DEFAULT 0
        CONSTRAINT ck_usage_records_cost CHECK (estimated_cost_usd >= 0),
    idempotency_key    TEXT
        CONSTRAINT uq_usage_records_idempotency UNIQUE,
    billing_period     DATE NOT NULL,
    recorded_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_usage_records_quantity
        CHECK (metric_type = 'storage_bytes_delta' OR quantity >= 0),
    CONSTRAINT fk_usage_records_case
        FOREIGN KEY (firm_id, case_id)
        REFERENCES public.cases (firm_id, id)
        ON DELETE SET NULL (case_id),
    CONSTRAINT fk_usage_records_agent_run
        FOREIGN KEY (firm_id, agent_run_id)
        REFERENCES public.agent_runs (firm_id, id)
        ON DELETE SET NULL (agent_run_id)
);

CREATE INDEX idx_usage_firm_period
    ON public.usage_records (firm_id, billing_period, metric_type);

CREATE TRIGGER trg_subscriptions_updated_at
    BEFORE UPDATE ON public.subscriptions
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();
