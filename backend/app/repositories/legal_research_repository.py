from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from typing import Any, Literal, Sequence
from uuid import UUID, uuid4

import asyncpg

from app.repositories.agent_repository import _build_or_tsquery
from app.schemas.legal_research import (
    HybridLegalMatch,
    LegalChunkResponse,
    LegalCitationItem,
    LegalDocumentDetailResponse,
    LegalDocumentSummaryResponse,
    LegalResearchSessionDetail,
    LegalResearchSessionSummary,
    LegalSourceResponse,
)
from app.services.embedding_service import format_pgvector
from app.utils.legal_chunker import LegalTextChunk

DEFAULT_MIN_VECTOR_SIMILARITY = 0.56
_RRF_K = 60


def _decode_meta(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except ValueError:
            return {}
    return {}


def fuse_hybrid_rankings(
    *,
    vector_rows: Sequence[dict[str, Any]],
    fts_rows: Sequence[dict[str, Any]],
    limit: int,
    min_vector_similarity: float = DEFAULT_MIN_VECTOR_SIMILARITY,
) -> list[HybridLegalMatch]:
    """Deterministically combine pgvector semantic hits and PostgreSQL FTS hits with RRF."""
    entries: dict[UUID, dict[str, Any]] = {}

    for rank_idx, row in enumerate(vector_rows, start=1):
        sim = float(row.get("vector_score") or 0.0)
        if sim < min_vector_similarity:
            continue
        cid = row["legal_chunk_id"]
        entries[cid] = {
            "row": dict(row),
            "vector_rank": rank_idx,
            "fts_rank": None,
            "vector_score": sim,
            "fts_score": 0.0,
        }

    for rank_idx, row in enumerate(fts_rows, start=1):
        fts_score = float(row.get("fts_score") or 0.0)
        cid = row["legal_chunk_id"]
        if cid in entries:
            entries[cid]["fts_rank"] = rank_idx
            entries[cid]["fts_score"] = max(entries[cid]["fts_score"], fts_score)
        else:
            entries[cid] = {
                "row": dict(row),
                "vector_rank": None,
                "fts_rank": rank_idx,
                "vector_score": float(row.get("vector_score") or 0.0),
                "fts_score": fts_score,
            }

    if not entries:
        return []

    scored: list[tuple[float, HybridLegalMatch]] = []
    # Maximum theoretical RRF score for 1st in both lists -> used to normalize [0, 1].
    max_rrf = (1.0 / (_RRF_K + 1)) + (1.0 / (_RRF_K + 1))
    for item in entries.values():
        v_rank = item["vector_rank"]
        f_rank = item["fts_rank"]
        rrf = 0.0
        if v_rank is not None:
            rrf += 1.0 / (_RRF_K + v_rank)
        if f_rank is not None:
            rrf += 1.0 / (_RRF_K + f_rank)

        if v_rank is not None and f_rank is not None:
            method: Literal["vector", "fts", "hybrid"] = "hybrid"
        elif v_rank is not None:
            method = "vector"
        else:
            method = "fts"

        # Blend normalized RRF (45%) + semantic/FTS signal (55%) for interpretable [0, 1] score.
        norm_rrf = min(1.0, rrf / max_rrf)
        base_sig = (
            max(item["vector_score"], min(1.0, item["fts_score"]))
            if method != "vector"
            else item["vector_score"]
        )
        hybrid_score = round(min(0.9999, 0.45 * norm_rrf + 0.55 * base_sig), 4)
        r = item["row"]
        scored.append(
            (
                hybrid_score,
                HybridLegalMatch(
                    legal_document_id=r["legal_document_id"],
                    legal_chunk_id=r["legal_chunk_id"],
                    source_id=r["source_id"],
                    title=r["title"],
                    citation_string=r.get("citation_string"),
                    source_title=r["source_title"],
                    source_type=r["source_type"],
                    authority_level=r["authority_level"],
                    jurisdiction=r["jurisdiction"],
                    court_name=r.get("court_name"),
                    is_global=r["firm_id"] is None,
                    section_ref=r.get("section_ref"),
                    heading=r.get("heading"),
                    snippet=r["snippet"],
                    retrieval_method=method,
                    vector_score=round(item["vector_score"], 4),
                    fts_score=round(item["fts_score"], 4),
                    hybrid_score=hybrid_score,
                ),
            )
        )

    scored.sort(key=lambda pair: (pair[0], pair[1].vector_score, pair[1].fts_score), reverse=True)
    return [pair[1] for pair in scored[:limit]]


class LegalResearchRepository:
    """SQL repository for global/firm legal corpus, hybrid RAG search, and citations."""

    async def list_sources(
        self, conn: asyncpg.Connection
    ) -> list[LegalSourceResponse]:
        rows = await conn.fetch(
            """
            SELECT ls.id, ls.firm_id, ls.source_code, ls.title,
                   ls.jurisdiction, ls.authority_level, ls.source_type,
                   ls.base_url, ls.is_active,
                   (
                       SELECT count(*) FROM public.legal_documents ld
                       WHERE ld.source_id = ls.id
                   ) AS document_count
            FROM public.legal_sources ls
            WHERE ls.is_active = true
            ORDER BY (ls.firm_id IS NULL) DESC, ls.title ASC
            """
        )
        return [
            LegalSourceResponse(
                **dict(r),
                is_global=r["firm_id"] is None,
            )
            for r in rows
        ]

    async def list_documents(
        self,
        conn: asyncpg.Connection,
        *,
        query: str | None = None,
        source_type: str | None = None,
        jurisdiction: str | None = None,
        limit: int = 50,
    ) -> list[LegalDocumentSummaryResponse]:
        conditions: list[str] = []
        params: list[Any] = []

        if source_type:
            params.append(source_type)
            conditions.append(f"ls.source_type = ${len(params)}")
        if jurisdiction:
            params.append(jurisdiction)
            conditions.append(f"ld.jurisdiction ILIKE ${len(params)}")

        tsq = _build_or_tsquery(query) if query and query.strip() else None
        if tsq:
            params.append(tsq)
            ts_idx = len(params)
            params.append(f"%{query.strip()}%")
            like_idx = len(params)
            conditions.append(
                f"""(
                    ld.title ILIKE ${like_idx}
                    OR COALESCE(ld.citation_string, '') ILIKE ${like_idx}
                    OR ls.title ILIKE ${like_idx}
                    OR EXISTS (
                        SELECT 1 FROM public.legal_document_chunks lcx
                        WHERE lcx.legal_document_id = ld.id
                          AND lcx.content_tsv @@ to_tsquery('english', ${ts_idx})
                    )
                )"""
            )

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        params.append(limit)
        rows = await conn.fetch(
            f"""
            SELECT ld.id, ld.source_id, ls.title AS source_title,
                   ls.source_type, ls.authority_level,
                   ld.firm_id, ld.citation_string, ld.title,
                   ld.court_name, ld.jurisdiction, ld.decision_date,
                   ld.status, ld.source_url,
                   (ld.storage_path IS NOT NULL) AS has_file,
                   ld.metadata, ld.created_at,
                   (
                       SELECT count(*) FROM public.legal_document_chunks lcc
                       WHERE lcc.legal_document_id = ld.id
                   ) AS chunk_count,
                   (
                       SELECT count(*) FROM public.legal_document_chunks lce
                       WHERE lce.legal_document_id = ld.id
                         AND lce.embedding IS NOT NULL
                   ) AS embedded_chunk_count
            FROM public.legal_documents ld
            JOIN public.legal_sources ls ON ls.id = ld.source_id
            {where_sql}
            ORDER BY (ld.firm_id IS NULL) DESC, ld.created_at DESC, ld.title ASC
            LIMIT ${len(params)}
            """,
            *params,
        )
        items: list[LegalDocumentSummaryResponse] = []
        for r in rows:
            matched_snippet = None
            matched_section = None
            if tsq:
                hit = await conn.fetchrow(
                    """
                    SELECT section_ref, left(content, 240) AS snippet
                    FROM public.legal_document_chunks
                    WHERE legal_document_id = $1
                      AND content_tsv @@ to_tsquery('english', $2)
                    ORDER BY ts_rank(content_tsv, to_tsquery('english', $2)) DESC
                    LIMIT 1
                    """,
                    r["id"],
                    tsq,
                )
                if hit:
                    matched_section = hit["section_ref"]
                    matched_snippet = hit["snippet"]
            items.append(
                LegalDocumentSummaryResponse(
                    id=r["id"],
                    source_id=r["source_id"],
                    source_title=r["source_title"],
                    source_type=r["source_type"],
                    authority_level=r["authority_level"],
                    firm_id=r["firm_id"],
                    is_global=r["firm_id"] is None,
                    citation_string=r["citation_string"],
                    title=r["title"],
                    court_name=r["court_name"],
                    jurisdiction=r["jurisdiction"],
                    decision_date=r["decision_date"],
                    status=r["status"],
                    source_url=r["source_url"],
                    has_file=bool(r["has_file"]),
                    metadata=_decode_meta(r["metadata"]),
                    chunk_count=int(r["chunk_count"] or 0),
                    embedded_chunk_count=int(r["embedded_chunk_count"] or 0),
                    matched_snippet=matched_snippet,
                    matched_section=matched_section,
                    created_at=r["created_at"],
                )
            )
        return items

    async def get_document_detail(
        self, conn: asyncpg.Connection, *, document_id: UUID
    ) -> LegalDocumentDetailResponse | None:
        r = await conn.fetchrow(
            """
            SELECT ld.id, ld.source_id, ls.title AS source_title,
                   ls.source_type, ls.authority_level,
                   ld.firm_id, ld.citation_string, ld.title,
                   ld.court_name, ld.jurisdiction, ld.decision_date,
                   ld.status, ld.source_url,
                   (ld.storage_path IS NOT NULL) AS has_file,
                   ld.metadata, ld.created_at
            FROM public.legal_documents ld
            JOIN public.legal_sources ls ON ls.id = ld.source_id
            WHERE ld.id = $1
            """,
            document_id,
        )
        if r is None:
            return None
        chunk_rows = await conn.fetch(
            """
            SELECT id, chunk_index, section_ref, heading, content,
                   (embedding IS NOT NULL) AS has_embedding
            FROM public.legal_document_chunks
            WHERE legal_document_id = $1
            ORDER BY chunk_index ASC
            """,
            document_id,
        )
        chunks = [
            LegalChunkResponse(
                id=c["id"],
                chunk_index=c["chunk_index"],
                section_ref=c["section_ref"],
                heading=c["heading"],
                content=c["content"],
                has_embedding=bool(c["has_embedding"]),
            )
            for c in chunk_rows
        ]
        return LegalDocumentDetailResponse(
            id=r["id"],
            source_id=r["source_id"],
            source_title=r["source_title"],
            source_type=r["source_type"],
            authority_level=r["authority_level"],
            firm_id=r["firm_id"],
            is_global=r["firm_id"] is None,
            citation_string=r["citation_string"],
            title=r["title"],
            court_name=r["court_name"],
            jurisdiction=r["jurisdiction"],
            decision_date=r["decision_date"],
            status=r["status"],
            source_url=r["source_url"],
            has_file=bool(r["has_file"]),
            metadata=_decode_meta(r["metadata"]),
            chunk_count=len(chunks),
            embedded_chunk_count=sum(1 for c in chunks if c.has_embedding),
            created_at=r["created_at"],
            chunks=chunks,
        )

    async def get_document_storage_info(
        self, conn: asyncpg.Connection, *, document_id: UUID
    ) -> dict[str, Any] | None:
        row = await conn.fetchrow(
            """
            SELECT id, firm_id, title, storage_bucket, storage_path, metadata
            FROM public.legal_documents
            WHERE id = $1
            """,
            document_id,
        )
        return dict(row) if row is not None else None

    async def detach_references_for_document(
        self, conn: asyncpg.Connection, *, document_id: UUID
    ) -> None:
        # Null both FK columns together before DELETE FROM legal_documents so
        # `trg_research_results_ref_tenant` / `trg_citations_ref_tenant` do not see
        # stale legal_chunk_id during cascade while preserving snapshot citations.
        await conn.execute(
            """
            UPDATE public.citations
            SET legal_document_id = NULL,
                legal_chunk_id = NULL
            WHERE legal_document_id = $1
               OR legal_chunk_id IN (
                   SELECT id FROM public.legal_document_chunks WHERE legal_document_id = $1
               )
            """,
            document_id,
        )
        await conn.execute(
            """
            UPDATE public.legal_research_results
            SET legal_document_id = NULL,
                legal_chunk_id = NULL
            WHERE legal_document_id = $1
               OR legal_chunk_id IN (
                   SELECT id FROM public.legal_document_chunks WHERE legal_document_id = $1
               )
            """,
            document_id,
        )

    async def delete_firm_document_returning_storage(
        self, conn: asyncpg.Connection, *, document_id: UUID
    ) -> dict[str, Any] | None:
        row = await conn.fetchrow(
            """
            DELETE FROM public.legal_documents
            WHERE id = $1
              AND firm_id IS NOT NULL
            RETURNING id, firm_id, storage_bucket, storage_path
            """,
            document_id,
        )
        return dict(row) if row is not None else None

    async def ensure_firm_source(
        self,
        conn: asyncpg.Connection,
        *,
        firm_id: UUID,
        source_title: str,
        source_type: str,
        authority_level: str,
        jurisdiction: str,
    ) -> UUID:
        slug = re.sub(r"[^A-Z0-9]+", "_", source_title.upper()).strip("_")[:50] or "FIRM_REF"
        src_id = await conn.fetchval(
            """
            SELECT id FROM public.legal_sources
            WHERE firm_id = $1 AND source_code = $2
            """,
            firm_id,
            slug,
        )
        if src_id is not None:
            return src_id
        return await conn.fetchval(
            """
            INSERT INTO public.legal_sources (
                firm_id, source_code, title, jurisdiction,
                authority_level, source_type, is_active
            )
            VALUES ($1, $2, $3, $4, $5, $6, true)
            RETURNING id
            """,
            firm_id,
            slug,
            source_title,
            jurisdiction,
            authority_level,
            source_type,
        )

    async def create_firm_document_with_chunks(
        self,
        conn: asyncpg.Connection,
        *,
        doc_id: UUID | None = None,
        firm_id: UUID,
        source_id: UUID | None = None,
        source_title: str,
        source_type: str,
        authority_level: str,
        jurisdiction: str,
        title: str,
        citation_string: str | None,
        court_name: str | None = None,
        decision_date: date | None = None,
        source_url: str | None = None,
        storage_bucket: str | None = None,
        storage_path: str | None = None,
        sha256_checksum: str | None = None,
        metadata: dict[str, Any] | None = None,
        chunks: Sequence[LegalTextChunk],
        embeddings: Sequence[Sequence[float] | None] | None = None,
        embedding_model: str | None = None,
    ) -> UUID:
        resolved_source_id = source_id or await self.ensure_firm_source(
            conn,
            firm_id=firm_id,
            source_title=source_title,
            source_type=source_type,
            authority_level=authority_level,
            jurisdiction=jurisdiction,
        )
        resolved_doc_id = doc_id or uuid4()

        await conn.execute(
            """
            INSERT INTO public.legal_documents (
                id, source_id, firm_id, citation_string, title,
                court_name, jurisdiction, decision_date, status,
                storage_bucket, storage_path, sha256_checksum,
                source_url, metadata
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, 'in_force', $9, $10, $11, $12, $13::jsonb)
            """,
            resolved_doc_id,
            resolved_source_id,
            firm_id,
            citation_string,
            title,
            court_name,
            jurisdiction,
            decision_date,
            storage_bucket,
            storage_path,
            sha256_checksum,
            source_url,
            json.dumps(metadata or {"kind": "firm_reference"}),
        )

        for idx, chunk in enumerate(chunks):
            vec = (
                embeddings[idx]
                if embeddings is not None and idx < len(embeddings)
                else None
            )
            vec_literal = format_pgvector(vec) if vec is not None else None
            await conn.execute(
                """
                INSERT INTO public.legal_document_chunks (
                    legal_document_id, firm_id, chunk_index,
                    section_ref, heading, content, token_count,
                    embedding, embedding_model, embedding_version
                )
                VALUES (
                    $1, $2, $3, $4, $5, $6, $7,
                    CASE WHEN $8::text IS NULL THEN NULL ELSE $8::text::extensions.vector END,
                    $9, 1
                )
                """,
                resolved_doc_id,
                firm_id,
                chunk.chunk_index,
                chunk.section_ref,
                chunk.heading,
                chunk.content,
                chunk.token_count,
                vec_literal,
                embedding_model if vec_literal is not None else None,
            )
        return resolved_doc_id

    async def create_firm_source_and_doc(
        self,
        conn: asyncpg.Connection,
        *,
        firm_id: UUID,
        source_title: str,
        source_type: str,
        authority_level: str,
        jurisdiction: str,
        title: str,
        citation_string: str | None,
        section_ref: str | None,
        content: str,
    ) -> UUID:
        from app.utils.legal_chunker import chunk_legal_text

        chunks = chunk_legal_text(
            content,
            default_section=section_ref,
            default_heading=title,
        )
        return await self.create_firm_document_with_chunks(
            conn,
            firm_id=firm_id,
            source_title=source_title,
            source_type=source_type,
            authority_level=authority_level,
            jurisdiction=jurisdiction,
            title=title,
            citation_string=citation_string,
            metadata={"kind": "firm_reference"},
            chunks=chunks,
        )

    # ------------------------------------------------------------------
    # Hybrid Vector (pgvector) + FTS Search (MUST run in user_transaction)
    # ------------------------------------------------------------------

    async def search_chunks_hybrid(
        self,
        conn: asyncpg.Connection,
        *,
        query_text: str,
        query_embedding: Sequence[float] | None,
        limit: int = 6,
        min_vector_similarity: float = DEFAULT_MIN_VECTOR_SIMILARITY,
        source_type: str | None = None,
        jurisdiction: str | None = None,
    ) -> list[HybridLegalMatch]:
        filter_parts: list[str] = ["ls.is_active = true"]
        filter_params: list[Any] = []
        if source_type:
            filter_params.append(source_type)
            filter_parts.append(f"ls.source_type = ${len(filter_params)}")
        if jurisdiction:
            filter_params.append(jurisdiction)
            filter_parts.append(f"ld.jurisdiction ILIKE ${len(filter_params)}")
        base_filter_sql = " AND ".join(filter_parts)

        candidate_limit = max(limit * 4, 18)
        vector_rows: list[dict[str, Any]] = []
        if query_embedding is not None:
            vec_literal = format_pgvector(query_embedding)
            vec_param_idx = len(filter_params) + 1
            sim_param_idx = len(filter_params) + 2
            lim_param_idx = len(filter_params) + 3
            rows = await conn.fetch(
                f"""
                SELECT lc.id AS legal_chunk_id,
                       lc.legal_document_id,
                       ld.source_id,
                       ld.firm_id,
                       ld.title,
                       ld.citation_string,
                       ls.title AS source_title,
                       ls.source_type,
                       ls.authority_level,
                       ld.jurisdiction,
                       ld.court_name,
                       lc.section_ref,
                       lc.heading,
                       left(lc.content, 900) AS snippet,
                       (1.0 - (lc.embedding OPERATOR(extensions.<=>) ${vec_param_idx}::extensions.vector)) AS vector_score,
                       0.0::float8 AS fts_score
                FROM public.legal_document_chunks lc
                JOIN public.legal_documents ld ON ld.id = lc.legal_document_id
                JOIN public.legal_sources ls ON ls.id = ld.source_id
                WHERE {base_filter_sql}
                  AND lc.embedding IS NOT NULL
                  AND (1.0 - (lc.embedding OPERATOR(extensions.<=>) ${vec_param_idx}::extensions.vector)) >= ${sim_param_idx}
                ORDER BY lc.embedding OPERATOR(extensions.<=>) ${vec_param_idx}::extensions.vector ASC
                LIMIT ${lim_param_idx}
                """,
                *filter_params,
                vec_literal,
                min_vector_similarity,
                candidate_limit,
            )
            vector_rows = [dict(r) for r in rows]

        fts_rows: list[dict[str, Any]] = []
        tsq = _build_or_tsquery(query_text)
        if tsq:
            ts_param_idx = len(filter_params) + 1
            like_param_idx = len(filter_params) + 2
            lim_param_idx = len(filter_params) + 3
            rows = await conn.fetch(
                f"""
                SELECT lc.id AS legal_chunk_id,
                       lc.legal_document_id,
                       ld.source_id,
                       ld.firm_id,
                       ld.title,
                       ld.citation_string,
                       ls.title AS source_title,
                       ls.source_type,
                       ls.authority_level,
                       ld.jurisdiction,
                       ld.court_name,
                       lc.section_ref,
                       lc.heading,
                       left(lc.content, 900) AS snippet,
                       0.0::float8 AS vector_score,
                       (
                           COALESCE(ts_rank_cd(lc.content_tsv, to_tsquery('english', ${ts_param_idx})), 0.0)
                           + CASE WHEN ld.title ILIKE ${like_param_idx} THEN 0.25 ELSE 0.0 END
                           + CASE WHEN COALESCE(ld.citation_string, '') ILIKE ${like_param_idx} THEN 0.30 ELSE 0.0 END
                           + CASE WHEN COALESCE(lc.section_ref, '') ILIKE ${like_param_idx} THEN 0.25 ELSE 0.0 END
                       )::float8 AS fts_score
                FROM public.legal_document_chunks lc
                JOIN public.legal_documents ld ON ld.id = lc.legal_document_id
                JOIN public.legal_sources ls ON ls.id = ld.source_id
                WHERE {base_filter_sql}
                  AND (
                      lc.content_tsv @@ to_tsquery('english', ${ts_param_idx})
                      OR ld.title ILIKE ${like_param_idx}
                      OR COALESCE(ld.citation_string, '') ILIKE ${like_param_idx}
                      OR COALESCE(lc.section_ref, '') ILIKE ${like_param_idx}
                  )
                ORDER BY fts_score DESC
                LIMIT ${lim_param_idx}
                """,
                *filter_params,
                tsq,
                f"%{query_text.strip()[:80]}%",
                candidate_limit,
            )
            fts_rows = [dict(r) for r in rows]

        return fuse_hybrid_rankings(
            vector_rows=vector_rows,
            fts_rows=fts_rows,
            limit=limit,
            min_vector_similarity=min_vector_similarity,
        )

    # ------------------------------------------------------------------
    # Research sessions, results & verified citations
    # ------------------------------------------------------------------

    async def save_research_session(
        self,
        conn: asyncpg.Connection,
        *,
        firm_id: UUID,
        owner_user_id: UUID,
        case_id: UUID | None,
        query_text: str,
        jurisdiction: str | None,
        synthesized_answer: str,
        matches: Sequence[HybridLegalMatch],
        citations: Sequence[LegalCitationItem],
    ) -> UUID:
        title = query_text.strip()[:120]
        session_id = await conn.fetchval(
            """
            INSERT INTO public.legal_research_sessions (
                firm_id, case_id, owner_user_id, title, query_text,
                jurisdiction, status, visibility, synthesized_answer
            )
            VALUES ($1, $2, $3, $4, $5, $6, 'completed', 'firm', $7)
            RETURNING id
            """,
            firm_id,
            case_id,
            owner_user_id,
            title,
            query_text,
            jurisdiction or "Pakistan",
            synthesized_answer,
        )

        result_by_chunk: dict[UUID, UUID] = {}
        for idx, m in enumerate(matches, start=1):
            res_id = await conn.fetchval(
                """
                INSERT INTO public.legal_research_results (
                    firm_id, session_id, legal_document_id, legal_chunk_id,
                    source_kind, rank_order, retrieval_method, relevance_score,
                    snippet, snapshot_title, snapshot_citation
                )
                VALUES ($1, $2, $3, $4, 'legal_corpus', $5, $6, $7, $8, $9, $10)
                RETURNING id
                """,
                firm_id,
                session_id,
                m.legal_document_id,
                m.legal_chunk_id,
                idx,
                m.retrieval_method,
                min(99.9999, max(0.0, float(m.hybrid_score))),
                m.snippet[:800],
                m.title[:240],
                m.citation_string,
            )
            result_by_chunk[m.legal_chunk_id] = res_id

        now = datetime.now(timezone.utc)
        for cit in citations:
            rr_id = (
                result_by_chunk.get(cit.legal_chunk_id)
                if cit.legal_chunk_id is not None
                else None
            )
            await conn.execute(
                """
                INSERT INTO public.citations (
                    firm_id, case_id, session_id, research_result_id,
                    legal_document_id, legal_chunk_id,
                    citation_text, quoted_excerpt, pinpoint_ref,
                    verification_status, verified_by, verified_at, created_by
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13)
                """,
                firm_id,
                case_id,
                session_id,
                rr_id,
                cit.legal_document_id,
                cit.legal_chunk_id,
                cit.citation_text[:240],
                cit.quoted_excerpt[:800] if cit.quoted_excerpt else None,
                cit.section_ref[:120] if cit.section_ref else None,
                cit.verification_status,
                owner_user_id if cit.verification_status == "verified" else None,
                now if cit.verification_status == "verified" else None,
                owner_user_id,
            )

        return session_id

    async def list_sessions(
        self,
        conn: asyncpg.Connection,
        *,
        case_id: UUID | None = None,
        limit: int = 25,
    ) -> list[LegalResearchSessionSummary]:
        params: list[Any] = []
        where_sql = ""
        if case_id is not None:
            params.append(case_id)
            where_sql = "WHERE s.case_id = $1"
        params.append(limit)
        rows = await conn.fetch(
            f"""
            SELECT s.id, s.title, s.query_text, s.jurisdiction,
                   s.status, s.case_id, s.synthesized_answer, s.created_at,
                   (
                       SELECT count(*) FROM public.legal_research_results r
                       WHERE r.session_id = s.id
                   ) AS result_count,
                   (
                       SELECT count(*) FROM public.citations c
                       WHERE c.session_id = s.id
                   ) AS citation_count
            FROM public.legal_research_sessions s
            {where_sql}
            ORDER BY s.created_at DESC
            LIMIT ${len(params)}
            """,
            *params,
        )
        return [
            LegalResearchSessionSummary(
                id=r["id"],
                title=r["title"],
                query_text=r["query_text"],
                jurisdiction=r["jurisdiction"],
                status=r["status"],
                case_id=r["case_id"],
                synthesized_answer=r["synthesized_answer"],
                result_count=int(r["result_count"] or 0),
                citation_count=int(r["citation_count"] or 0),
                created_at=r["created_at"],
            )
            for r in rows
        ]

    async def get_session_detail(
        self, conn: asyncpg.Connection, *, session_id: UUID
    ) -> LegalResearchSessionDetail | None:
        s = await conn.fetchrow(
            """
            SELECT id, title, query_text, jurisdiction, status,
                   case_id, synthesized_answer, created_at
            FROM public.legal_research_sessions
            WHERE id = $1
            """,
            session_id,
        )
        if s is None:
            return None

        res_rows = await conn.fetch(
            """
            SELECT r.legal_document_id, r.legal_chunk_id,
                   r.retrieval_method, r.relevance_score, r.snippet,
                   r.snapshot_title, r.snapshot_citation,
                   ld.source_id, ld.firm_id, ld.jurisdiction, ld.court_name,
                   ls.title AS source_title, ls.source_type, ls.authority_level,
                   lc.section_ref, lc.heading
            FROM public.legal_research_results r
            LEFT JOIN public.legal_documents ld ON ld.id = r.legal_document_id
            LEFT JOIN public.legal_sources ls ON ls.id = ld.source_id
            LEFT JOIN public.legal_document_chunks lc ON lc.id = r.legal_chunk_id
            WHERE r.session_id = $1
            ORDER BY r.rank_order ASC
            """,
            session_id,
        )
        matches: list[HybridLegalMatch] = []
        for r in res_rows:
            if r["legal_document_id"] is None or r["legal_chunk_id"] is None or r["source_id"] is None:
                continue
            matches.append(
                HybridLegalMatch(
                    legal_document_id=r["legal_document_id"],
                    legal_chunk_id=r["legal_chunk_id"],
                    source_id=r["source_id"],
                    title=r["snapshot_title"],
                    citation_string=r["snapshot_citation"],
                    source_title=r["source_title"] or "",
                    source_type=r["source_type"] or "statute",
                    authority_level=r["authority_level"] or "statutory",
                    jurisdiction=r["jurisdiction"] or "Pakistan",
                    court_name=r["court_name"],
                    is_global=r["firm_id"] is None,
                    section_ref=r["section_ref"],
                    heading=r["heading"],
                    snippet=r["snippet"] or "",
                    retrieval_method=r["retrieval_method"],
                    vector_score=0.0,
                    fts_score=0.0,
                    hybrid_score=float(r["relevance_score"] or 0.0),
                )
            )

        cit_rows = await conn.fetch(
            """
            SELECT c.legal_document_id, c.legal_chunk_id,
                   c.citation_text, c.quoted_excerpt, c.pinpoint_ref,
                   c.verification_status,
                   ld.title AS doc_title,
                   r.retrieval_method, r.relevance_score
            FROM public.citations c
            LEFT JOIN public.legal_documents ld ON ld.id = c.legal_document_id
            LEFT JOIN public.legal_research_results r ON r.id = c.research_result_id
            WHERE c.session_id = $1
            ORDER BY c.created_at ASC
            """,
            session_id,
        )
        citations = [
            LegalCitationItem(
                legal_document_id=c["legal_document_id"],
                legal_chunk_id=c["legal_chunk_id"],
                title=c["doc_title"] or c["citation_text"],
                citation_text=c["citation_text"],
                section_ref=c["pinpoint_ref"],
                quoted_excerpt=c["quoted_excerpt"] or "",
                relevance_reason=None,
                verification_status=c["verification_status"],
                retrieval_method=c["retrieval_method"] or "hybrid",
                relevance_score=float(c["relevance_score"] or 0.0),
            )
            for c in cit_rows
            if c["legal_document_id"] is not None
        ]
        return LegalResearchSessionDetail(
            id=s["id"],
            title=s["title"],
            query_text=s["query_text"],
            jurisdiction=s["jurisdiction"],
            status=s["status"],
            case_id=s["case_id"],
            synthesized_answer=s["synthesized_answer"],
            result_count=len(matches),
            citation_count=len(citations),
            created_at=s["created_at"],
            matches=matches,
            citations=citations,
        )
