-- =============================================================================
-- 0002_identity_and_workspaces.sql
-- Module 1: profiles, law_firms (personal & firm workspaces), firm_memberships.
-- Onboarding uses FastAPI idempotent provisioning (no auth.users trigger).
-- =============================================================================

CREATE TABLE public.profiles (
    id                   UUID PRIMARY KEY
        CONSTRAINT fk_profiles_auth_user REFERENCES auth.users(id) ON DELETE CASCADE,
    full_name            TEXT NOT NULL,
    email                TEXT NOT NULL,
    phone                TEXT,
    bar_license_number   TEXT,
    avatar_storage_path  TEXT,
    timezone             TEXT NOT NULL DEFAULT 'Asia/Karachi',
    locale               TEXT NOT NULL DEFAULT 'en',
    default_firm_id      UUID,
    onboarding_completed BOOLEAN NOT NULL DEFAULT false,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE public.law_firms (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name                TEXT NOT NULL,
    slug                TEXT NOT NULL
        CONSTRAINT uq_law_firms_slug UNIQUE,
    workspace_type      TEXT NOT NULL
        CONSTRAINT ck_law_firms_workspace_type CHECK (workspace_type IN ('personal', 'firm')),
    owner_user_id       UUID NOT NULL
        CONSTRAINT fk_law_firms_owner REFERENCES public.profiles(id) ON DELETE RESTRICT,
    jurisdiction        TEXT,
    city                TEXT,
    registration_number TEXT,
    billing_email       TEXT,
    is_active           BOOLEAN NOT NULL DEFAULT true,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_law_firms_owner ON public.law_firms (owner_user_id);

-- Enforce at most one personal workspace per user.
CREATE UNIQUE INDEX uq_law_firms_one_personal_per_owner
    ON public.law_firms (owner_user_id)
    WHERE workspace_type = 'personal';

ALTER TABLE public.profiles
    ADD CONSTRAINT fk_profiles_default_firm
    FOREIGN KEY (default_firm_id)
    REFERENCES public.law_firms(id)
    ON DELETE SET NULL;

CREATE TABLE public.firm_memberships (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id       UUID NOT NULL
        CONSTRAINT fk_firm_memberships_firm REFERENCES public.law_firms(id) ON DELETE CASCADE,
    user_id       UUID
        CONSTRAINT fk_firm_memberships_user REFERENCES public.profiles(id) ON DELETE CASCADE,
    invited_email TEXT,
    role          TEXT NOT NULL
        CONSTRAINT ck_firm_memberships_role
        CHECK (role IN ('owner', 'admin', 'lawyer', 'paralegal', 'viewer')),
    status        TEXT NOT NULL DEFAULT 'active'
        CONSTRAINT ck_firm_memberships_status
        CHECK (status IN ('invited', 'active', 'suspended', 'removed')),
    invited_by    UUID
        CONSTRAINT fk_firm_memberships_invited_by REFERENCES public.profiles(id) ON DELETE SET NULL,
    joined_at     TIMESTAMPTZ,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_firm_memberships_firm_id UNIQUE (firm_id, id),
    CONSTRAINT ck_firm_memberships_identity CHECK (user_id IS NOT NULL OR invited_email IS NOT NULL)
);

CREATE UNIQUE INDEX uq_firm_memberships_active_user
    ON public.firm_memberships (firm_id, user_id)
    WHERE user_id IS NOT NULL;

CREATE UNIQUE INDEX uq_firm_memberships_pending_email
    ON public.firm_memberships (firm_id, lower(invited_email))
    WHERE status = 'invited' AND invited_email IS NOT NULL;

CREATE INDEX idx_firm_memberships_user_active
    ON public.firm_memberships (user_id, firm_id)
    WHERE status = 'active';

CREATE TRIGGER trg_profiles_updated_at
    BEFORE UPDATE ON public.profiles
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();

CREATE TRIGGER trg_law_firms_updated_at
    BEFORE UPDATE ON public.law_firms
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();

CREATE TRIGGER trg_firm_memberships_updated_at
    BEFORE UPDATE ON public.firm_memberships
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();
