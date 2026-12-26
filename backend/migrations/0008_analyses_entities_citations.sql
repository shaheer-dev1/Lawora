-- =============================================================================
-- 0008_analyses_entities_citations.sql
-- Module 3 cont.: document_analyses, extracted_entities.
-- Module 6 cont.: citations.
-- Plus cross-tenant legal-corpus reference validation trigger.
-- =============================================================================

CREATE TABLE public.document_analyses (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id           UUID NOT NULL,
    case_id           UUID NOT NULL,
    document_id       UUID NOT NULL,
    created_by        UUID
        CONSTRAINT fk_doc_analyses_created_by REFERENCES public.profiles(id) ON DELETE SET NULL,
    agent_run_id      UUID,
    analysis_type     TEXT NOT NULL
        CONSTRAINT ck_doc_analyses_type CHECK (analysis_type IN (
            'summary', 'timeline', 'risk_assessment',
            'key_issues', 'contradictions', 'custom'
        )),
    provider          TEXT NOT NULL,
    model_name        TEXT NOT NULL,
    prompt_version    TEXT NOT NULL,
    status            TEXT NOT NULL DEFAULT 'pending'
        CONSTRAINT ck_doc_analyses_status CHECK (status IN ('pending', 'completed', 'failed')),
    summary           TEXT,
    structured_output JSONB NOT NULL DEFAULT '{}'::jsonb,
    confidence_score  NUMERIC(4, 3)
        CONSTRAINT ck_doc_analyses_confidence
        CHECK (confidence_score IS NULL OR (confidence_score >= 0 AND confidence_score <= 1)),
    input_tokens      INTEGER
        CONSTRAINT ck_doc_analyses_in_tokens CHECK (input_tokens IS NULL OR input_tokens >= 0),
    output_tokens     INTEGER
        CONSTRAINT ck_doc_analyses_out_tokens CHECK (output_tokens IS NULL OR output_tokens >= 0),
    error_message     TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_doc_analyses_firm_id UNIQUE (firm_id, id),
    CONSTRAINT fk_doc_analyses_document
        FOREIGN KEY (firm_id, case_id, document_id)
        REFERENCES public.case_documents (firm_id, case_id, id)
        ON DELETE CASCADE,
    CONSTRAINT fk_doc_analyses_agent_run
        FOREIGN KEY (firm_id, agent_run_id)
        REFERENCES public.agent_runs (firm_id, id)
        ON DELETE SET NULL (agent_run_id)
);

CREATE INDEX idx_doc_analyses_doc
    ON public.document_analyses (firm_id, document_id, created_at DESC);

CREATE TABLE public.extracted_entities (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id          UUID NOT NULL,
    case_id          UUID NOT NULL,
    document_id      UUID NOT NULL,
    analysis_id      UUID,
    entity_type      TEXT NOT NULL
        CONSTRAINT ck_extracted_entities_type CHECK (entity_type IN (
            'person', 'organization', 'court', 'judge', 'statute', 'section',
            'case_citation', 'date', 'deadline', 'monetary_amount', 'location', 'case_number'
        )),
    entity_value     TEXT NOT NULL,
    normalized_value TEXT,
    page_number      INTEGER
        CONSTRAINT ck_extracted_entities_page CHECK (page_number IS NULL OR page_number >= 1),
    char_start       INTEGER
        CONSTRAINT ck_extracted_entities_char_start CHECK (char_start IS NULL OR char_start >= 0),
    char_end         INTEGER,
    context_snippet  TEXT,
    confidence_score NUMERIC(4, 3)
        CONSTRAINT ck_extracted_entities_confidence
        CHECK (confidence_score IS NULL OR (confidence_score >= 0 AND confidence_score <= 1)),
    verified_by      UUID
        CONSTRAINT fk_extracted_entities_verified_by REFERENCES public.profiles(id) ON DELETE SET NULL,
    verified_at      TIMESTAMPTZ,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_extracted_entities_char_range CHECK (
        (char_start IS NULL AND char_end IS NULL)
        OR (char_start IS NOT NULL AND char_end IS NOT NULL AND char_end >= char_start)
    ),
    CONSTRAINT fk_extracted_entities_document
        FOREIGN KEY (firm_id, case_id, document_id)
        REFERENCES public.case_documents (firm_id, case_id, id)
        ON DELETE CASCADE,
    CONSTRAINT fk_extracted_entities_analysis
        FOREIGN KEY (firm_id, analysis_id)
        REFERENCES public.document_analyses (firm_id, id)
        ON DELETE SET NULL (analysis_id)
);

CREATE INDEX idx_extracted_entities_case_type
    ON public.extracted_entities (firm_id, case_id, entity_type);

CREATE INDEX idx_extracted_entities_doc
    ON public.extracted_entities (firm_id, document_id);

CREATE TABLE public.citations (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id             UUID NOT NULL
        CONSTRAINT fk_citations_firm REFERENCES public.law_firms(id) ON DELETE CASCADE,
    case_id             UUID,
    session_id          UUID,
    research_result_id  UUID,
    analysis_id         UUID,
    legal_document_id   UUID
        CONSTRAINT fk_citations_legal_doc REFERENCES public.legal_documents(id) ON DELETE SET NULL,
    legal_chunk_id      UUID
        CONSTRAINT fk_citations_legal_chunk REFERENCES public.legal_document_chunks(id) ON DELETE SET NULL,
    case_document_id    UUID,
    citation_text       TEXT NOT NULL,
    quoted_excerpt      TEXT,
    pinpoint_ref        TEXT,
    verification_status TEXT NOT NULL DEFAULT 'unverified'
        CONSTRAINT ck_citations_verification
        CHECK (verification_status IN ('unverified', 'verified', 'disputed', 'not_found')),
    verified_by         UUID
        CONSTRAINT fk_citations_verified_by REFERENCES public.profiles(id) ON DELETE SET NULL,
    verified_at         TIMESTAMPTZ,
    created_by          UUID
        CONSTRAINT fk_citations_created_by REFERENCES public.profiles(id) ON DELETE SET NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_citations_case
        FOREIGN KEY (firm_id, case_id)
        REFERENCES public.cases (firm_id, id)
        ON DELETE CASCADE,
    CONSTRAINT fk_citations_session
        FOREIGN KEY (firm_id, session_id)
        REFERENCES public.legal_research_sessions (firm_id, id)
        ON DELETE SET NULL (session_id),
    CONSTRAINT fk_citations_research_result
        FOREIGN KEY (firm_id, research_result_id)
        REFERENCES public.legal_research_results (firm_id, id)
        ON DELETE SET NULL (research_result_id),
    CONSTRAINT fk_citations_analysis
        FOREIGN KEY (firm_id, analysis_id)
        REFERENCES public.document_analyses (firm_id, id)
        ON DELETE SET NULL (analysis_id),
    CONSTRAINT fk_citations_case_doc
        FOREIGN KEY (firm_id, case_document_id)
        REFERENCES public.case_documents (firm_id, id)
        ON DELETE SET NULL (case_document_id)
);

CREATE INDEX idx_citations_case ON public.citations (firm_id, case_id);
CREATE INDEX idx_citations_session ON public.citations (firm_id, session_id);
CREATE INDEX idx_citations_verification ON public.citations (firm_id, verification_status);

-- Ensure nullable legal_document / legal_chunk references are either global
-- (firm_id IS NULL) or belong to the same firm as the referencing row.
CREATE OR REPLACE FUNCTION private.enforce_research_ref_tenant()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_ref_firm_id UUID;
BEGIN
    IF NEW.legal_document_id IS NOT NULL THEN
        SELECT d.firm_id INTO v_ref_firm_id
        FROM public.legal_documents d
        WHERE d.id = NEW.legal_document_id;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Referenced legal_document not found.' USING ERRCODE = '23503';
        END IF;
        IF v_ref_firm_id IS NOT NULL AND v_ref_firm_id <> NEW.firm_id THEN
            RAISE EXCEPTION 'Cross-firm legal_document reference is not allowed.'
                USING ERRCODE = '23514';
        END IF;
    END IF;

    IF NEW.legal_chunk_id IS NOT NULL THEN
        SELECT c.firm_id INTO v_ref_firm_id
        FROM public.legal_document_chunks c
        WHERE c.id = NEW.legal_chunk_id;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Referenced legal_document_chunk not found.' USING ERRCODE = '23503';
        END IF;
        IF v_ref_firm_id IS NOT NULL AND v_ref_firm_id <> NEW.firm_id THEN
            RAISE EXCEPTION 'Cross-firm legal_document_chunk reference is not allowed.'
                USING ERRCODE = '23514';
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION private.enforce_research_ref_tenant() FROM PUBLIC, anon;

CREATE TRIGGER trg_research_results_ref_tenant
    BEFORE INSERT OR UPDATE OF legal_document_id, legal_chunk_id, firm_id
    ON public.legal_research_results
    FOR EACH ROW EXECUTE FUNCTION private.enforce_research_ref_tenant();

CREATE TRIGGER trg_citations_ref_tenant
    BEFORE INSERT OR UPDATE OF legal_document_id, legal_chunk_id, firm_id
    ON public.citations
    FOR EACH ROW EXECUTE FUNCTION private.enforce_research_ref_tenant();

CREATE TRIGGER trg_doc_analyses_updated_at
    BEFORE UPDATE ON public.document_analyses
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();

CREATE TRIGGER trg_extracted_entities_updated_at
    BEFORE UPDATE ON public.extracted_entities
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();

CREATE TRIGGER trg_citations_updated_at
    BEFORE UPDATE ON public.citations
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();
