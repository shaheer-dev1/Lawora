-- =============================================================================
-- 0003_clients_and_cases.sql
-- Module 2: clients, cases, case_parties, case_events.
-- Uses column-specific ON DELETE SET NULL (<col>) on composite tenant FKs.
-- =============================================================================

CREATE TABLE public.clients (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id            UUID NOT NULL
        CONSTRAINT fk_clients_firm REFERENCES public.law_firms(id) ON DELETE RESTRICT,
    owner_user_id      UUID NOT NULL
        CONSTRAINT fk_clients_owner REFERENCES public.profiles(id) ON DELETE RESTRICT,
    client_type        TEXT NOT NULL
        CONSTRAINT ck_clients_type CHECK (client_type IN ('individual', 'organization')),
    full_name          TEXT NOT NULL,
    email              TEXT,
    phone              TEXT,
    address            TEXT,
    identification_ref TEXT,
    notes              TEXT,
    is_archived        BOOLEAN NOT NULL DEFAULT false,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_clients_firm_id UNIQUE (firm_id, id)
);

CREATE INDEX idx_clients_firm_name
    ON public.clients (firm_id, lower(full_name))
    WHERE NOT is_archived;

CREATE TABLE public.cases (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id            UUID NOT NULL
        CONSTRAINT fk_cases_firm REFERENCES public.law_firms(id) ON DELETE RESTRICT,
    owner_user_id      UUID NOT NULL
        CONSTRAINT fk_cases_owner REFERENCES public.profiles(id) ON DELETE RESTRICT,
    assigned_lawyer_id UUID
        CONSTRAINT fk_cases_assigned_lawyer REFERENCES public.profiles(id) ON DELETE SET NULL,
    primary_client_id  UUID,
    case_number        TEXT,
    title              TEXT NOT NULL,
    description        TEXT,
    case_type          TEXT NOT NULL DEFAULT 'general',
    court_name         TEXT,
    court_location     TEXT,
    jurisdiction       TEXT,
    judge_name         TEXT,
    status             TEXT NOT NULL DEFAULT 'open'
        CONSTRAINT ck_cases_status
        CHECK (status IN ('open', 'pending', 'stayed', 'closed', 'archived')),
    priority           TEXT NOT NULL DEFAULT 'medium'
        CONSTRAINT ck_cases_priority
        CHECK (priority IN ('low', 'medium', 'high', 'urgent')),
    visibility         TEXT NOT NULL DEFAULT 'firm'
        CONSTRAINT ck_cases_visibility
        CHECK (visibility IN ('firm', 'private')),
    filing_date        DATE,
    next_hearing_at    TIMESTAMPTZ,
    closed_at          TIMESTAMPTZ,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_cases_firm_id UNIQUE (firm_id, id),
    CONSTRAINT fk_cases_primary_client
        FOREIGN KEY (firm_id, primary_client_id)
        REFERENCES public.clients (firm_id, id)
        ON DELETE SET NULL (primary_client_id)
);

CREATE UNIQUE INDEX uq_cases_firm_number
    ON public.cases (firm_id, case_number)
    WHERE case_number IS NOT NULL;

CREATE INDEX idx_cases_firm_status_next_hearing
    ON public.cases (firm_id, status, next_hearing_at);

CREATE INDEX idx_cases_owner ON public.cases (firm_id, owner_user_id);
CREATE INDEX idx_cases_assigned ON public.cases (firm_id, assigned_lawyer_id);

CREATE TABLE public.case_parties (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id           UUID NOT NULL,
    case_id           UUID NOT NULL,
    client_id         UUID,
    party_role        TEXT NOT NULL
        CONSTRAINT ck_case_parties_role CHECK (party_role IN (
            'client', 'plaintiff', 'defendant', 'petitioner', 'respondent',
            'witness', 'opposing_counsel', 'co_counsel', 'expert', 'other'
        )),
    full_name         TEXT NOT NULL,
    organization_name TEXT,
    contact_email     TEXT,
    contact_phone     TEXT,
    advocate_name     TEXT,
    notes             TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_case_parties_case
        FOREIGN KEY (firm_id, case_id)
        REFERENCES public.cases (firm_id, id)
        ON DELETE CASCADE,
    CONSTRAINT fk_case_parties_client
        FOREIGN KEY (firm_id, client_id)
        REFERENCES public.clients (firm_id, id)
        ON DELETE SET NULL (client_id)
);

CREATE INDEX idx_case_parties_case ON public.case_parties (firm_id, case_id);
CREATE INDEX idx_case_parties_client
    ON public.case_parties (firm_id, client_id)
    WHERE client_id IS NOT NULL;

CREATE TABLE public.case_events (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id     UUID NOT NULL,
    case_id     UUID NOT NULL,
    created_by  UUID
        CONSTRAINT fk_case_events_created_by REFERENCES public.profiles(id) ON DELETE SET NULL,
    event_type  TEXT NOT NULL
        CONSTRAINT ck_case_events_type CHECK (event_type IN (
            'filing', 'hearing', 'order', 'status_change', 'note',
            'document', 'client_communication', 'deadline', 'ai_summary', 'other'
        )),
    title       TEXT NOT NULL,
    description TEXT,
    event_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    visibility  TEXT NOT NULL DEFAULT 'firm'
        CONSTRAINT ck_case_events_visibility CHECK (visibility IN ('firm', 'private')),
    metadata    JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_case_events_firm_id UNIQUE (firm_id, id),
    CONSTRAINT fk_case_events_case
        FOREIGN KEY (firm_id, case_id)
        REFERENCES public.cases (firm_id, id)
        ON DELETE CASCADE
);

CREATE INDEX idx_case_events_timeline
    ON public.case_events (firm_id, case_id, event_at DESC);

CREATE TRIGGER trg_clients_updated_at
    BEFORE UPDATE ON public.clients
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();

CREATE TRIGGER trg_cases_updated_at
    BEFORE UPDATE ON public.cases
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();

CREATE TRIGGER trg_case_parties_updated_at
    BEFORE UPDATE ON public.case_parties
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();

CREATE TRIGGER trg_case_events_updated_at
    BEFORE UPDATE ON public.case_events
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();
