-- =============================================================================
-- 0006_documents_and_research_base.sql
-- Module 3 base: case_documents, document_chunks (no embedding column yet).
-- Module 6 base: legal_research_sessions, legal_research_results.
-- =============================================================================

CREATE TABLE public.case_documents (
    id                     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id                UUID NOT NULL,
    case_id                UUID NOT NULL,
    uploaded_by            UUID NOT NULL
        CONSTRAINT fk_case_documents_uploaded_by REFERENCES public.profiles(id) ON DELETE RESTRICT,
    storage_bucket         TEXT NOT NULL DEFAULT 'case-documents'
        CONSTRAINT ck_case_documents_bucket CHECK (storage_bucket = 'case-documents'),
    storage_path           TEXT NOT NULL
        CONSTRAINT uq_case_documents_storage_path UNIQUE,
    original_filename      TEXT NOT NULL,
    mime_type              TEXT NOT NULL,
    file_size_bytes        BIGINT NOT NULL
        CONSTRAINT ck_case_documents_size CHECK (file_size_bytes > 0),
    sha256_checksum        TEXT,
    page_count             INTEGER
        CONSTRAINT ck_case_documents_pages CHECK (page_count IS NULL OR page_count >= 0),
    document_category      TEXT NOT NULL DEFAULT 'other'
        CONSTRAINT ck_case_documents_category CHECK (document_category IN (
            'pleading', 'evidence', 'order', 'judgment',
            'contract', 'affidavit', 'correspondence', 'other'
        )),
    processing_status      TEXT NOT NULL DEFAULT 'pending'
        CONSTRAINT ck_case_documents_processing_status CHECK (processing_status IN (
            'pending', 'extracting', 'ocr_processing', 'chunking',
            'analyzing', 'ready', 'failed'
        )),
    processing_error       TEXT,
    ocr_used               BOOLEAN NOT NULL DEFAULT false,
    extracted_text_preview TEXT,
    visibility             TEXT NOT NULL DEFAULT 'firm'
        CONSTRAINT ck_case_documents_visibility CHECK (visibility IN ('firm', 'private')),
    created_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_case_documents_firm_id UNIQUE (firm_id, id),
    CONSTRAINT uq_case_documents_firm_case_id UNIQUE (firm_id, case_id, id),
    CONSTRAINT ck_case_documents_storage_path_format CHECK (
        storage_path ~ '^[0-9a-f-]{36}/[0-9a-f-]{36}/[0-9a-f-]{36}/[0-9a-f-]{36}\.[a-z0-9]{1,10}$'
        AND storage_path LIKE firm_id::text || '/' || case_id::text || '/' || id::text || '/%'
    ),
    CONSTRAINT fk_case_documents_case
        FOREIGN KEY (firm_id, case_id)
        REFERENCES public.cases (firm_id, id)
        ON DELETE CASCADE
);

CREATE INDEX idx_case_documents_case_created
    ON public.case_documents (firm_id, case_id, created_at DESC);

CREATE INDEX idx_case_documents_processing
    ON public.case_documents (processing_status)
    WHERE processing_status NOT IN ('ready', 'failed');

CREATE TABLE public.document_chunks (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id           UUID NOT NULL,
    case_id           UUID NOT NULL,
    document_id       UUID NOT NULL,
    chunk_index       INTEGER NOT NULL
        CONSTRAINT ck_document_chunks_index CHECK (chunk_index >= 0),
    content           TEXT NOT NULL,
    content_tsv       TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
    page_start        INTEGER
        CONSTRAINT ck_document_chunks_page_start CHECK (page_start IS NULL OR page_start >= 1),
    page_end          INTEGER,
    section_heading   TEXT,
    token_count       INTEGER
        CONSTRAINT ck_document_chunks_tokens CHECK (token_count IS NULL OR token_count >= 0),
    embedding_model   TEXT,
    embedding_version INTEGER NOT NULL DEFAULT 1,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_document_chunks_firm_id UNIQUE (firm_id, id),
    CONSTRAINT uq_document_chunks_doc_index UNIQUE (document_id, chunk_index),
    CONSTRAINT ck_document_chunks_page_range CHECK (
        (page_start IS NULL AND page_end IS NULL)
        OR (page_start IS NOT NULL AND page_end IS NOT NULL AND page_end >= page_start)
    ),
    CONSTRAINT fk_document_chunks_document
        FOREIGN KEY (firm_id, case_id, document_id)
        REFERENCES public.case_documents (firm_id, case_id, id)
        ON DELETE CASCADE
);

CREATE INDEX idx_document_chunks_tsv ON public.document_chunks USING GIN (content_tsv);

CREATE TABLE public.legal_research_sessions (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id            UUID NOT NULL
        CONSTRAINT fk_research_sessions_firm REFERENCES public.law_firms(id) ON DELETE CASCADE,
    case_id            UUID,
    owner_user_id      UUID NOT NULL
        CONSTRAINT fk_research_sessions_owner REFERENCES public.profiles(id) ON DELETE RESTRICT,
    title              TEXT NOT NULL,
    query_text         TEXT NOT NULL,
    jurisdiction       TEXT,
    status             TEXT NOT NULL DEFAULT 'active'
        CONSTRAINT ck_research_sessions_status CHECK (status IN ('active', 'completed', 'archived')),
    visibility         TEXT NOT NULL DEFAULT 'firm'
        CONSTRAINT ck_research_sessions_visibility CHECK (visibility IN ('firm', 'private')),
    synthesized_answer TEXT,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_research_sessions_firm_id UNIQUE (firm_id, id),
    CONSTRAINT fk_research_sessions_case
        FOREIGN KEY (firm_id, case_id)
        REFERENCES public.cases (firm_id, id)
        ON DELETE SET NULL (case_id)
);

CREATE INDEX idx_research_sessions_firm_case
    ON public.legal_research_sessions (firm_id, case_id, created_at DESC);

CREATE TABLE public.legal_research_results (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id           UUID NOT NULL,
    session_id        UUID NOT NULL,
    legal_document_id UUID
        CONSTRAINT fk_research_results_legal_doc REFERENCES public.legal_documents(id) ON DELETE SET NULL,
    legal_chunk_id    UUID
        CONSTRAINT fk_research_results_legal_chunk REFERENCES public.legal_document_chunks(id) ON DELETE SET NULL,
    case_document_id  UUID,
    case_chunk_id     UUID,
    source_kind       TEXT NOT NULL
        CONSTRAINT ck_research_results_source_kind
        CHECK (source_kind IN ('legal_corpus', 'case_document', 'external_web')),
    rank_order        INTEGER NOT NULL
        CONSTRAINT ck_research_results_rank CHECK (rank_order >= 1),
    retrieval_method  TEXT NOT NULL
        CONSTRAINT ck_research_results_method
        CHECK (retrieval_method IN ('vector', 'fts', 'hybrid', 'external_web')),
    relevance_score   NUMERIC(6, 4),
    snippet           TEXT,
    external_url      TEXT,
    snapshot_title    TEXT NOT NULL,
    snapshot_citation TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_research_results_firm_id UNIQUE (firm_id, id),
    CONSTRAINT uq_research_results_session_rank UNIQUE (session_id, rank_order),
    CONSTRAINT fk_research_results_session
        FOREIGN KEY (firm_id, session_id)
        REFERENCES public.legal_research_sessions (firm_id, id)
        ON DELETE CASCADE,
    CONSTRAINT fk_research_results_case_doc
        FOREIGN KEY (firm_id, case_document_id)
        REFERENCES public.case_documents (firm_id, id)
        ON DELETE SET NULL (case_document_id),
    CONSTRAINT fk_research_results_case_chunk
        FOREIGN KEY (firm_id, case_chunk_id)
        REFERENCES public.document_chunks (firm_id, id)
        ON DELETE SET NULL (case_chunk_id)
);

CREATE TRIGGER trg_case_documents_updated_at
    BEFORE UPDATE ON public.case_documents
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();

CREATE TRIGGER trg_document_chunks_updated_at
    BEFORE UPDATE ON public.document_chunks
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();

CREATE TRIGGER trg_research_sessions_updated_at
    BEFORE UPDATE ON public.legal_research_sessions
    FOR EACH ROW EXECUTE FUNCTION private.set_updated_at();
