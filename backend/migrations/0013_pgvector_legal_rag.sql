-- =============================================================================
-- 0013_pgvector_legal_rag.sql
-- Phase 7: Enable pgvector extension and add 768-dimension semantic embedding
-- column + HNSW cosine index to public.legal_document_chunks for hybrid RAG.
-- Model: Gemini gemini-embedding-001 (output_dimensionality=768, L2-normalized).
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;

GRANT USAGE ON SCHEMA extensions TO authenticated;

ALTER TABLE public.legal_document_chunks
    ADD COLUMN IF NOT EXISTS embedding extensions.vector(768);

CREATE INDEX IF NOT EXISTS ix_legal_doc_chunks_embedding_hnsw
    ON public.legal_document_chunks
    USING hnsw (embedding extensions.vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

CREATE INDEX IF NOT EXISTS idx_legal_doc_chunks_firm_doc
    ON public.legal_document_chunks (firm_id, legal_document_id);
