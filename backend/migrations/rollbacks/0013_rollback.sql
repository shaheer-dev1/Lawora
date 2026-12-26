-- Rollback for 0013_pgvector_legal_rag.sql
DROP INDEX IF EXISTS public.idx_legal_doc_chunks_firm_doc;
DROP INDEX IF EXISTS public.ix_legal_doc_chunks_embedding_hnsw;
ALTER TABLE public.legal_document_chunks DROP COLUMN IF EXISTS embedding;
DROP EXTENSION IF EXISTS vector;
