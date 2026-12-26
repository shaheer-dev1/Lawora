-- =============================================================================
-- 0005_legal_corpus.sql
-- Module 5: legal_sources, legal_documents, legal_document_chunks.
-- `firm_id IS NULL` represents the global shared reference library.
-- NOTE: Embedding vector column is deferred to RAG phase (0012).
-- =============================================================================

CREATE TABLE public.legal_sources (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id         UUID
        CONSTRAINT fk_legal_sources_firm REFERENCES public.law_firms(id) ON DELETE CASCADE,
    source_code     TEXT NOT NULL,
    title           TEXT NOT NULL,
    jurisdiction    TEXT NOT NULL,
    authority_level TEXT NOT NULL DEFAULT 'primary'
        CONSTRAINT ck_legal_sources_authority
        CHECK (authority_level IN ('constitutional', 'statutory', 'appellate', 'tribunal', 'secondary', 'internal')),
    source_type     TEXT NOT NULL
        CONSTRAINT ck_legal_sources_type
        CHECK (source_type IN ('statute', 'case_law', 'regulation', 'constitution', 'practice_note', 'template')),
    base_url        TEXT,
    is_active       BOOLEAN NOT NULL DEFAULT true,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX uq_legal_sources_global
    ON public.legal_sources (source_code)
    WHERE firm_id IS NULL;

CREATE UNIQUE INDEX uq_legal_sources_firm
    ON public.legal_sources (firm_id, source_code)
    WHERE firm_id IS NOT NULL;

CREATE TABLE public.legal_documents (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id       UUID NOT NULL
        CONSTRAINT fk_legal_documents_source REFERENCES public.legal_sources(id) ON DELETE RESTRICT,
    firm_id         UUID
        CONSTRAINT fk_legal_documents_firm REFERENCES public.law_firms(id) ON DELETE CASCADE,
    external_id     TEXT,
    citation_string TEXT,
    title           TEXT NOT NULL,
    court_name      TEXT,
    jurisdiction    TEXT NOT NULL,
    decision_date   DATE,
    effective_date  DATE,
    status          TEXT NOT NULL DEFAULT 'in_force'
        CONSTRAINT ck_legal_documents_status
        CHECK (status IN ('in_force', 'amended', 'repealed', 'overruled', 'draft')),
    storage_bucket  TEXT
        CONSTRAINT ck_legal_documents_bucket
        CHECK (storage_bucket IS NULL OR storage_bucket = 'legal-references'),
    storage_path    TEXT
        CONSTRAINT uq_legal_documents_storage_path UNIQUE,
    sha256_checksum TEXT,
    source_url      TEXT,
    metadata        JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_legal_documents_storage_path_format CHECK (
        storage_path IS NULL OR (
            (
                firm_id IS NULL
                AND storage_path ~ '^global/[0-9a-f-]{36}/[0-9a-f-]{36}\.[a-z0-9]{1,10}$'
                AND storage_path LIKE 'global/' || source_id::text || '/' || id::text || '.%'
            ) OR (
                firm_id IS NOT NULL
                AND storage_path ~ '^firms/[0-9a-f-]{36}/[0-9a-f-]{36}/[0-9a-f-]{36}\.[a-z0-9]{1,10}$'
                AND storage_path LIKE 'firms/' || firm_id::text || '/' || source_id::text || '/' || id::text || '.%'
            )
        )
    )
);

CREATE INDEX idx_legal_docs_source ON public.legal_documents (source_id);
CREATE INDEX idx_legal_docs_jurisdiction_date ON public.legal_documents (jurisdiction, decision_date DESC);
CREATE INDEX idx_legal_docs_firm ON public.legal_documents (firm_id) WHERE firm_id IS NOT NULL;

CREATE TABLE public.legal_document_chunks (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    legal_document_id UUID NOT NULL
        CONSTRAINT fk_legal_chunks_document REFERENCES public.legal_documents(id) ON DELETE CASCADE,
    firm_id           UUID
        CONSTRAINT fk_legal_chunks_firm REFERENCES public.law_firms(id) ON DELETE CASCADE,
    chunk_index       INTEGER NOT NULL
        CONSTRAINT ck_legal_chunks_index CHECK (chunk_index >= 0),
    section_ref       TEXT,
    heading           TEXT,
    content           TEXT NOT NULL,
    content_tsv       TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
    token_count       INTEGER
        CONSTRAINT ck_legal_chunks_tokens CHECK (token_count IS NULL OR token_count >= 0),
    embedding_model   TEXT,
    embedding_version INTEGER NOT NULL DEFAULT 1,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_legal_chunks_doc_index UNIQUE (legal_document_id, chunk_index)
);

CREATE INDEX idx_legal_chunks_tsv ON public.legal_document_chunks USING GIN (content_tsv);

-- Standard MATCH SIMPLE composite FKs skip checks when firm_id IS NULL.
-- Enforce exact `IS NOT DISTINCT FROM` tenant parity across corpus hierarchy.
CREATE OR REPLACE FUNCTION private.enforce_legal_corpus_tenant()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_parent_firm_id UUID;
BEGIN
    IF TG_TABLE_NAME = 'legal_documents' THEN
        SELECT s.firm_id INTO v_parent_firm_id
        FROM public.legal_sources s
        WHERE s.id = NEW.source_id;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Referenced legal_source not found.' USING ERRCODE = '23503';
        END IF;
        IF NEW.firm_id IS DISTINCT FROM v_parent_firm_id THEN
            RAISE EXCEPTION 'legal_documents.firm_id must match legal_sources.firm_id.'
                USING ERRCODE = '23514';
        END IF;
    ELSIF TG_TABLE_NAME = 'legal_document_chunks' THEN
        SELECT d.firm_id INTO v_parent_firm_id
        FROM public.legal_documents d
        WHERE d.id = NEW.legal_document_id;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Referenced legal_document not found.' USING ERRCODE = '23503';
        END IF;
        IF NEW.firm_id IS DISTINCT FROM v_parent_firm_id THEN
            RAISE EXCEPTION 'legal_document_chunks.firm_id must match legal_documents.firm_id.'
                USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION private.enforce_legal_corpus_tenant() FROM PUBLIC, anon;

CREATE TRIGGER trg_legal_documents_tenant
    BEFORE INSERT OR UPDATE OF source_id, firm_id ON public.legal_documents
    FOR EACH ROW EXECUTE FUNCTION private.enforce_legal_corpus_tenant();

CREATE TRIGGER trg_legal_chunks_tenant
    BEFORE INSERT OR UPDATE OF legal_document_id, firm_id ON public.legal_document_chunks
    FOR EACH ROW EXECUTE FUNCTION private.enforce_legal_corpus_tenant();

CREATE TRIGGER trg_legal_sources_updated_at
    BEFORE UPDATE ON public.legal_sources
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();

CREATE TRIGGER trg_legal_documents_updated_at
    BEFORE UPDATE ON public.legal_documents
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();

CREATE TRIGGER trg_legal_chunks_updated_at
    BEFORE UPDATE ON public.legal_document_chunks
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();
