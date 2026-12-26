from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import date
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import asyncpg
from fastapi import status

from app.config.settings import Settings
from app.core.exceptions import AppException
from app.core.security import VerifiedJwtClaims
from app.database.connection import DatabaseManager
from app.repositories.case_repository import CaseRepository
from app.repositories.legal_research_repository import LegalResearchRepository
from app.schemas.legal_research import (
    CreateFirmLegalDocumentRequest,
    HybridLegalMatch,
    LegalAuthorityLevel,
    LegalCitationItem,
    LegalDocumentDetailResponse,
    LegalDocumentDownloadResponse,
    LegalDocumentListResponse,
    LegalRagQueryRequest,
    LegalRagResponse,
    LegalResearchSessionDetail,
    LegalResearchSessionListResponse,
    LegalSourceListResponse,
    LegalSourceType,
)
from app.services.embedding_service import GeminiEmbeddingClient
from app.services.storage_service import SupabaseStorageClient
from app.utils.legal_chunker import LegalTextChunk, chunk_legal_text
from app.utils.pdf_extractor import DocumentExtractionError, extract_pdf_text

logger = logging.getLogger("casediary.legal_research")

LEGAL_REFERENCES_BUCKET = "legal-references"
_SIGNED_DOWNLOAD_TTL_SECONDS = 120
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._\- ]+")
_ROMAN_URDU_HINT_RE = re.compile(
    r"\b(?:mein|kya|hai|hain|ka|ki|ke|agar|qanoon|qanooni|saza|batao|konsi|konse|karwai|wapas|mil)\b",
    re.IGNORECASE,
)

_RAG_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "key_points": {"type": "array", "items": {"type": "string"}},
        "relevant_sections": {"type": "array", "items": {"type": "string"}},
        "insufficient_evidence": {"type": "boolean"},
        "citations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "source_idx": {"type": "integer"},
                    "section_ref": {"type": "string"},
                    "quoted_excerpt": {"type": "string"},
                    "relevance_reason": {"type": "string"},
                },
                "required": ["source_idx", "quoted_excerpt", "relevance_reason"],
            },
        },
        "warnings": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "answer",
        "key_points",
        "relevant_sections",
        "insufficient_evidence",
        "citations",
        "warnings",
    ],
}

_RAG_SYSTEM_INSTRUCTION = """You are Lawora's Pakistan Legal Research Assistant.
You are given ONLY a numbered list (`source_idx = 0..N-1`) of retrieved excerpts from Lawora's authorized legal corpus (Pakistani statutes, constitutional articles, court rules, superior court judgments, and firm-imported legal references).

STRICT ANTI-HALLUCINATION RULES:
1. Answer STRICTLY using the supplied retrieved excerpts. NEVER cite, invent, or pull from memory any statute, section, article, order/rule, or reported judgment (`PLD`, `SCMR`, `CLC`, `YLR`, `PCrLJ`, etc.) that does NOT explicitly appear in the supplied retrieved excerpts.
2. Language matching: Respond clearly in English if the question is in English, OR clear Roman Urdu (keeping exact English Act titles, Section/Article numbers, and PLD citations intact) if asked in Roman Urdu.
3. If the retrieved excerpts do NOT actually address the user's legal question or topic, set `insufficient_evidence = true`, leave `citations = []`, and honestly state that the currently stored legal database does not contain an authentic source covering this exact topic.
4. For every legal proposition you make, cite the exact `source_idx` from the supplied excerpts in `citations`, copy/quote the supporting phrase in `quoted_excerpt`, specify `section_ref`, and explain briefly in `relevance_reason`.
5. Keep `relevant_sections` populated with concise pinpoints (e.g. `"Section 489-F PPC"`, `"PLD 2018 SC 595"`).
6. Include in `warnings` a brief reminder to verify statutory text against the official Pakistan Code / Gazette / official law reports."""


def _sanitize_pdf_filename(raw_name: str | None) -> str:
    base = Path(raw_name or "legal-reference.pdf").name.strip()
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip(" ._")
    if not cleaned:
        cleaned = "legal-reference.pdf"
    if not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned}.pdf"
    return cleaned[:200]


def _looks_roman_urdu(text: str) -> bool:
    return bool(_ROMAN_URDU_HINT_RE.search(text))


def _no_source_message(query: str) -> str:
    if _looks_roman_urdu(query):
        return (
            "Is sawal ke mutabiq Lawora ke authorized Pakistani legal database mein "
            "koi authentic statutory provision, rule, ya judgment source maujood nahi mila. "
            "Kisi ghalat ya fabricated qanoon se bachne ke liye jawab generate nahi kiya gaya — "
            "aap Legal Library tab se mutallika Act ya judgment ka PDF import kar ke dobara pooch sakte hain."
        )
    return (
        "No matching authentic statutory provision, rule, or judgment was found in the "
        "stored Lawora legal corpus for this query. To prevent fabricated citations, "
        "no unverified legal authority was generated. You can import the relevant Act, rule, "
        "or judgment PDF in the Legal Library tab and ask again."
    )


class LegalResearchService:
    """Service for legal corpus management, PDF import/chunking, hybrid RAG search, and citations."""

    def __init__(
        self,
        db_manager: DatabaseManager,
        repository: LegalResearchRepository | None = None,
        case_repository: CaseRepository | None = None,
        storage_client: SupabaseStorageClient | None = None,
        embedding_client: GeminiEmbeddingClient | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._db = db_manager
        self._repo = repository or LegalResearchRepository()
        self._cases = case_repository or CaseRepository()
        self._settings = settings or Settings()
        self._storage = storage_client
        self._embeddings = embedding_client or GeminiEmbeddingClient(self._settings)

    async def list_sources(
        self, claims: VerifiedJwtClaims
    ) -> LegalSourceListResponse:
        async with self._db.user_transaction(claims) as conn:
            items = await self._repo.list_sources(conn)
            return LegalSourceListResponse(items=items, total=len(items))

    async def list_documents(
        self,
        claims: VerifiedJwtClaims,
        *,
        query: str | None = None,
        source_type: str | None = None,
        jurisdiction: str | None = None,
        limit: int = 50,
    ) -> LegalDocumentListResponse:
        async with self._db.user_transaction(claims) as conn:
            items = await self._repo.list_documents(
                conn,
                query=query,
                source_type=source_type,
                jurisdiction=jurisdiction,
                limit=limit,
            )
            return LegalDocumentListResponse(items=items, total=len(items))

    async def get_document_detail(
        self, claims: VerifiedJwtClaims, *, document_id: UUID
    ) -> LegalDocumentDetailResponse:
        async with self._db.user_transaction(claims) as conn:
            detail = await self._repo.get_document_detail(conn, document_id=document_id)
            if detail is None:
                raise AppException(
                    "Legal reference document not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="legal_document_not_found",
                )
            return detail

    async def _authorize_firm_writer(self, claims: VerifiedJwtClaims) -> UUID:
        async with self._db.user_transaction(claims) as conn:
            firm_id = await self._cases.resolve_default_firm_id(conn, user_id=claims.sub)
            if firm_id is None:
                raise AppException(
                    "No active workspace found.",
                    status_code=status.HTTP_409_CONFLICT,
                    code="workspace_not_initialized",
                )
            is_allowed = await conn.fetchval(
                "SELECT private.has_firm_role($1, ARRAY['owner', 'admin', 'lawyer'])",
                firm_id,
            )
            if not is_allowed:
                raise AppException(
                    "Only firm owners, admins, or lawyers can add legal references.",
                    status_code=status.HTTP_403_FORBIDDEN,
                    code="forbidden",
                )
            return firm_id

    async def _best_effort_embed_chunks(
        self,
        *,
        title: str,
        citation_string: str | None,
        chunks: list[LegalTextChunk],
    ) -> list[list[float]] | None:
        if not self._embeddings.is_configured or not chunks:
            return None
        texts = [
            " | ".join(
                p
                for p in (
                    title,
                    citation_string,
                    c.section_ref,
                    c.heading,
                    c.content,
                )
                if p
            )
            for c in chunks
        ]
        try:
            return await self._embeddings.embed_documents(texts)
        except AppException as exc:
            logger.warning(
                "legal_chunk_embedding_skipped",
                extra={"code": exc.code},
            )
            return None

    async def add_firm_reference(
        self, claims: VerifiedJwtClaims, payload: CreateFirmLegalDocumentRequest
    ) -> LegalDocumentDetailResponse:
        firm_id = await self._authorize_firm_writer(claims)
        chunks = chunk_legal_text(
            payload.content,
            default_section=payload.section_ref,
            default_heading=payload.title,
        )
        if not chunks:
            raise AppException(
                "Could not split legal text into searchable chunks.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="invalid_content",
            )

        # Generate Gemini embeddings outside any DB transaction!
        embeddings = await self._best_effort_embed_chunks(
            title=payload.title,
            citation_string=payload.citation_string,
            chunks=chunks,
        )

        try:
            async with self._db.system_transaction() as conn:
                doc_id = await self._repo.create_firm_document_with_chunks(
                    conn,
                    firm_id=firm_id,
                    source_title=payload.source_title,
                    source_type=payload.source_type,
                    authority_level=payload.authority_level,
                    jurisdiction=payload.jurisdiction,
                    title=payload.title,
                    citation_string=payload.citation_string,
                    court_name=payload.court_name,
                    decision_date=payload.decision_date,
                    source_url=payload.source_url,
                    metadata={
                        "kind": "firm_reference",
                        "uploaded_by": str(claims.sub),
                    },
                    chunks=chunks,
                    embeddings=embeddings,
                    embedding_model=self._embeddings.model_name if embeddings else None,
                )
        except asyncpg.PostgresError as exc:
            raise AppException(
                "Could not save legal reference document.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="legal_reference_save_failed",
            ) from exc

        return await self.get_document_detail(claims, document_id=doc_id)

    async def import_firm_pdf(
        self,
        claims: VerifiedJwtClaims,
        *,
        source_title: str,
        title: str,
        filename: str | None,
        content_bytes: bytes,
        source_type: LegalSourceType = "case_law",
        authority_level: LegalAuthorityLevel = "internal",
        jurisdiction: str = "Pakistan",
        citation_string: str | None = None,
        court_name: str | None = None,
        decision_date: date | None = None,
        source_url: str | None = None,
    ) -> LegalDocumentDetailResponse:
        if self._storage is None:
            raise AppException(
                "Document storage client is not configured.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="storage_not_configured",
            )

        firm_id = await self._authorize_firm_writer(claims)
        safe_filename = _sanitize_pdf_filename(filename)

        # Extract text off the event loop (PyMuPDF + optional OCR fallback).
        try:
            extraction = await asyncio.to_thread(
                extract_pdf_text,
                content_bytes,
                max_size_bytes=self._settings.document_max_size_bytes,
            )
        except DocumentExtractionError as exc:
            raise AppException(
                exc.message,
                status_code=(
                    status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
                    if exc.code == "file_too_large"
                    else status.HTTP_400_BAD_REQUEST
                ),
                code=exc.code,
            ) from exc

        if not extraction.full_text:
            raise AppException(
                extraction.ocr_warning
                or "No readable text could be extracted from this PDF.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="no_extractable_text",
            )

        page_marked_text = "\n\n".join(
            f"[Page {c.page_start}]\n{c.content}" if c.page_start else c.content
            for c in extraction.chunks
            if c.content.strip()
        ) or extraction.full_text

        chunks = chunk_legal_text(page_marked_text, default_heading=title)
        if not chunks:
            raise AppException(
                "PDF yielded no usable text chunks for legal indexing.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="no_extractable_text",
            )

        # Embed chunks outside any DB lock before touching Storage/DB.
        embeddings = await self._best_effort_embed_chunks(
            title=title,
            citation_string=citation_string,
            chunks=chunks,
        )

        # Ensure source_id first so Storage path complies strictly with
        # firms/<firm_id>/<source_id>/<doc_id>.pdf
        async with self._db.system_transaction() as conn:
            source_id = await self._repo.ensure_firm_source(
                conn,
                firm_id=firm_id,
                source_title=source_title.strip(),
                source_type=source_type,
                authority_level=authority_level,
                jurisdiction=jurisdiction.strip(),
            )

        doc_id = uuid4()
        storage_path = f"firms/{firm_id}/{source_id}/{doc_id}.pdf".lower()
        await self._storage.upload_bytes(
            bucket=LEGAL_REFERENCES_BUCKET,
            path=storage_path,
            content=content_bytes,
            content_type="application/pdf",
        )

        try:
            async with self._db.system_transaction() as conn:
                await self._repo.create_firm_document_with_chunks(
                    conn,
                    doc_id=doc_id,
                    firm_id=firm_id,
                    source_id=source_id,
                    source_title=source_title.strip(),
                    source_type=source_type,
                    authority_level=authority_level,
                    jurisdiction=jurisdiction.strip(),
                    title=title.strip(),
                    citation_string=citation_string.strip() if citation_string else None,
                    court_name=court_name.strip() if court_name else None,
                    decision_date=decision_date,
                    source_url=source_url.strip() if source_url else None,
                    storage_bucket=LEGAL_REFERENCES_BUCKET,
                    storage_path=storage_path,
                    sha256_checksum=extraction.sha256_checksum,
                    metadata={
                        "kind": "imported_pdf",
                        "original_filename": safe_filename,
                        "page_count": extraction.page_count,
                        "ocr_used": extraction.ocr_used,
                        "uploaded_by": str(claims.sub),
                    },
                    chunks=chunks,
                    embeddings=embeddings,
                    embedding_model=self._embeddings.model_name if embeddings else None,
                )
        except Exception as exc:
            logger.warning(
                "legal_pdf_db_insert_failed_cleaning_storage",
                extra={"error_type": type(exc).__name__},
            )
            try:
                await self._storage.delete_object(
                    bucket=LEGAL_REFERENCES_BUCKET, path=storage_path
                )
            except Exception:
                logger.warning("legal_pdf_orphan_cleanup_failed")
            if isinstance(exc, asyncpg.PostgresError):
                raise AppException(
                    "Could not save imported legal PDF metadata.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="legal_reference_save_failed",
                ) from exc
            raise

        return await self.get_document_detail(claims, document_id=doc_id)

    async def create_download_url(
        self, claims: VerifiedJwtClaims, *, document_id: UUID
    ) -> LegalDocumentDownloadResponse:
        if self._storage is None:
            raise AppException(
                "Document storage client is not configured.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="storage_not_configured",
            )
        async with self._db.user_transaction(claims) as conn:
            info = await self._repo.get_document_storage_info(
                conn, document_id=document_id
            )
        if info is None:
            raise AppException(
                "Legal reference document not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="legal_document_not_found",
            )
        if not info.get("storage_bucket") or not info.get("storage_path"):
            raise AppException(
                "This reference entry contains structured text only and has no attached PDF file.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="no_attached_file",
            )
        meta = info.get("metadata")
        if isinstance(meta, str):
            try:
                meta = json.loads(meta)
            except ValueError:
                meta = {}
        orig_name = (
            meta.get("original_filename") if isinstance(meta, dict) else None
        ) or f"{info['title'][:80]}.pdf"
        safe_name = _sanitize_pdf_filename(str(orig_name))

        signed_url = await self._storage.create_signed_download_url(
            bucket=info["storage_bucket"],
            path=info["storage_path"],
            expires_in_seconds=_SIGNED_DOWNLOAD_TTL_SECONDS,
            download_filename=safe_name,
        )
        return LegalDocumentDownloadResponse(
            signed_url=signed_url,
            expires_in_seconds=_SIGNED_DOWNLOAD_TTL_SECONDS,
            filename=safe_name,
            mime_type="application/pdf",
        )

    async def delete_firm_document(
        self, claims: VerifiedJwtClaims, *, document_id: UUID
    ) -> None:
        async with self._db.user_transaction(claims) as conn:
            info = await self._repo.get_document_storage_info(
                conn, document_id=document_id
            )
            if info is None or info.get("firm_id") is None:
                raise AppException(
                    "Legal reference not found or is a global source.",
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="legal_document_not_found",
                )
            can_delete = await conn.fetchval(
                "SELECT private.has_firm_role($1, ARRAY['owner', 'admin'])",
                info["firm_id"],
            )
            if not can_delete:
                raise AppException(
                    "Only firm owners or admins can delete legal references.",
                    status_code=status.HTTP_403_FORBIDDEN,
                    code="forbidden",
                )

        async with self._db.system_transaction() as conn:
            await self._repo.detach_references_for_document(
                conn, document_id=document_id
            )
            deleted = await self._repo.delete_firm_document_returning_storage(
                conn, document_id=document_id
            )
            if deleted is None:
                raise AppException(
                    "Legal reference not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="legal_document_not_found",
                )
            if deleted.get("storage_bucket") and deleted.get("storage_path") and self._storage is not None:
                await self._storage.delete_object(
                    bucket=deleted["storage_bucket"],
                    path=deleted["storage_path"],
                )

    async def retrieve_hybrid(
        self,
        claims: VerifiedJwtClaims,
        *,
        query_text: str,
        source_type: str | None = None,
        jurisdiction: str | None = None,
        limit: int = 6,
    ) -> tuple[list[HybridLegalMatch], str, list[str]]:
        """Generate query embedding outside DB TX, then run pgvector+FTS hybrid search under RLS."""
        warnings: list[str] = []
        query_embedding: list[float] | None = None
        mode = "fts_only"

        if self._embeddings.is_configured:
            try:
                query_embedding = await self._embeddings.embed_query(query_text)
                mode = "hybrid"
            except AppException as exc:
                logger.warning("rag_query_embedding_fallback", extra={"code": exc.code})
                warnings.append(
                    "Semantic vector search temporarily fell back to keyword search."
                )
        else:
            warnings.append(
                "GEMINI_API_KEY is not configured; using PostgreSQL keyword search only."
            )

        async with self._db.user_transaction(claims) as conn:
            matches = await self._repo.search_chunks_hybrid(
                conn,
                query_text=query_text,
                query_embedding=query_embedding,
                limit=limit,
                source_type=source_type,
                jurisdiction=jurisdiction,
            )
        return matches, mode, warnings

    async def rag_query(
        self, claims: VerifiedJwtClaims, payload: LegalRagQueryRequest
    ) -> LegalRagResponse:
        # 1. Authorize workspace and optional case under RLS before doing work.
        async with self._db.user_transaction(claims) as conn:
            if payload.case_id is not None:
                case = await self._cases.get_case(conn, case_id=payload.case_id)
                if case is None:
                    raise AppException(
                        "Case not found in your workspace.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="case_not_found",
                    )
                firm_id = case.firm_id
            else:
                firm_id = await self._cases.resolve_default_firm_id(conn, user_id=claims.sub)
                if firm_id is None:
                    raise AppException(
                        "No active workspace found.",
                        status_code=status.HTTP_409_CONFLICT,
                        code="workspace_not_initialized",
                    )

        # 2. Retrieve hybrid semantic + FTS candidates strictly under RLS.
        matches, retrieval_mode, warnings = await self.retrieve_hybrid(
            claims,
            query_text=payload.query,
            source_type=payload.source_type,
            jurisdiction=payload.jurisdiction,
            limit=payload.limit,
        )

        # 3. Zero-hallucination guard when no authentic source passed relevance filtering.
        if not matches:
            honest_msg = _no_source_message(payload.query)
            warnings.append("No relevant legal document matched this query in the corpus.")
            session_id = None
            if payload.save_session:
                async with self._db.system_transaction() as conn:
                    session_id = await self._repo.save_research_session(
                        conn,
                        firm_id=firm_id,
                        owner_user_id=claims.sub,
                        case_id=payload.case_id,
                        query_text=payload.query,
                        jurisdiction=payload.jurisdiction,
                        synthesized_answer=honest_msg,
                        matches=[],
                        citations=[],
                    )
            return LegalRagResponse(
                session_id=session_id,
                query=payload.query,
                grounded=False,
                retrieval_mode=retrieval_mode,
                answer=honest_msg,
                key_points=[],
                relevant_sections=[],
                citations=[],
                matches=[],
                warnings=warnings,
                model_name=self._settings.gemini_model,
            )

        # 4. Require Gemini LLM for grounded synthesis; fail clearly if not configured.
        if not self._embeddings.is_configured:
            raise AppException(
                "Gemini API is not configured on the backend. Set GEMINI_API_KEY in backend/.env for AI answer synthesis.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="ai_not_configured",
            )

        llm_parsed = await self._generate_rag_answer(query=payload.query, matches=matches)
        insufficient = bool(llm_parsed.get("insufficient_evidence", False))

        # 5. Post-validate citations ONLY against actual retrieved chunk rows (`source_idx`).
        validated_citations: list[LegalCitationItem] = []
        seen_chunk_ids: set[UUID] = set()
        for raw_c in llm_parsed.get("citations") or []:
            if not isinstance(raw_c, dict):
                continue
            idx = raw_c.get("source_idx")
            if not isinstance(idx, int) or idx < 0 or idx >= len(matches):
                continue
            m = matches[idx]
            if m.legal_chunk_id in seen_chunk_ids:
                continue
            seen_chunk_ids.add(m.legal_chunk_id)
            sec_ref = str(raw_c.get("section_ref") or m.section_ref or "").strip() or None
            citation_label = (
                m.citation_string
                or (f"{m.title} ({sec_ref})" if sec_ref else m.title)
            )
            validated_citations.append(
                LegalCitationItem(
                    legal_document_id=m.legal_document_id,
                    legal_chunk_id=m.legal_chunk_id,
                    title=m.title,
                    citation_text=citation_label,
                    section_ref=sec_ref,
                    quoted_excerpt=str(raw_c.get("quoted_excerpt") or m.snippet[:280]).strip(),
                    relevance_reason=str(raw_c.get("relevance_reason") or "").strip() or None,
                    verification_status="verified",
                    retrieval_method=m.retrieval_method,
                    relevance_score=m.hybrid_score,
                )
            )

        relevant_sections = [
            str(s).strip()
            for s in (llm_parsed.get("relevant_sections") or [])
            if str(s).strip()
        ]
        if not insufficient and not relevant_sections:
            relevant_sections = [
                m.section_ref for m in matches if m.section_ref
            ][:6]

        llm_warnings = [
            str(w).strip() for w in (llm_parsed.get("warnings") or []) if str(w).strip()
        ]
        all_warnings = list(dict.fromkeys([*warnings, *llm_warnings]))
        answer = str(llm_parsed.get("answer") or "").strip() or _no_source_message(payload.query)
        grounded = not insufficient and len(validated_citations) > 0

        if insufficient:
            validated_citations = []
            relevant_sections = []

        session_id = None
        if payload.save_session:
            async with self._db.system_transaction() as conn:
                session_id = await self._repo.save_research_session(
                    conn,
                    firm_id=firm_id,
                    owner_user_id=claims.sub,
                    case_id=payload.case_id,
                    query_text=payload.query,
                    jurisdiction=payload.jurisdiction,
                    synthesized_answer=answer,
                    matches=matches,
                    citations=validated_citations,
                )

        return LegalRagResponse(
            session_id=session_id,
            query=payload.query,
            grounded=grounded,
            retrieval_mode=retrieval_mode,
            answer=answer,
            key_points=[
                str(p).strip()
                for p in (llm_parsed.get("key_points") or [])
                if str(p).strip()
            ],
            relevant_sections=relevant_sections,
            citations=validated_citations,
            matches=matches,
            warnings=all_warnings,
            model_name=self._settings.gemini_model,
        )

    async def _generate_rag_answer(
        self,
        *,
        query: str,
        matches: list[HybridLegalMatch],
    ) -> dict[str, Any]:
        api_key = (
            self._settings.gemini_api_key.get_secret_value()
            if self._settings.gemini_api_key is not None
            else None
        )
        if not api_key:
            raise AppException(
                "Gemini API is not configured on the backend.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="ai_not_configured",
            )

        context_items = [
            {
                "source_idx": idx,
                "source_title": m.source_title,
                "source_type": m.source_type,
                "authority_level": m.authority_level,
                "title": m.title,
                "citation_string": m.citation_string,
                "court_name": m.court_name,
                "section_ref": m.section_ref,
                "heading": m.heading,
                "retrieval_method": m.retrieval_method,
                "hybrid_score": m.hybrid_score,
                "excerpt": m.snippet,
            }
            for idx, m in enumerate(matches)
        ]
        prompt = (
            f"LAWYER LEGAL QUESTION:\n{query}\n\n"
            f"RETRIEVED AUTHORIZED LEGAL EXCERPTS (JSON):\n{json.dumps(context_items, default=str)}\n\n"
            "Synthesize an accurate legal research answer grounded strictly in these excerpts. "
            "If these excerpts do not actually answer the question, set insufficient_evidence=true."
        )

        last_exc: Exception | None = None
        response: Any = None
        for attempt in range(2):
            try:
                response = await asyncio.wait_for(
                    asyncio.to_thread(self._call_gemini_rag_sync, api_key, prompt),
                    timeout=self._settings.gemini_timeout_seconds,
                )
                break
            except asyncio.TimeoutError as exc:
                raise AppException(
                    "Legal research generation timed out. Please try again.",
                    status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                    code="ai_timeout",
                ) from exc
            except Exception as exc:
                last_exc = exc
                err_text = str(exc).lower()
                is_transient_503 = "503" in err_text or "unavailable" in err_text
                if is_transient_503 and attempt == 0:
                    await asyncio.sleep(1.5)
                    continue
                logger.warning(
                    "legal_rag_gemini_failed",
                    extra={"error_type": type(exc).__name__},
                )
                if (
                    "429" in err_text
                    or "quota" in err_text
                    or "rate" in err_text
                    or "resource_exhausted" in err_text
                ):
                    raise AppException(
                        "Gemini API quota or rate limit exceeded. Please try again later.",
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        code="ai_quota_exceeded",
                    ) from exc
                if "api key" in err_text or "401" in err_text or "403" in err_text:
                    raise AppException(
                        "Gemini API authentication failed.",
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        code="ai_auth_failed",
                    ) from exc
                raise AppException(
                    "Legal research synthesis failed. Please try again.",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    code="ai_provider_error",
                ) from exc

        raw_text = (getattr(response, "text", None) or "").strip()
        if not raw_text:
            raise AppException(
                "AI model returned an empty legal research response.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="ai_empty_response",
            ) from last_exc
        try:
            parsed = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise AppException(
                "AI model returned an unreadable legal research format.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="ai_invalid_response",
            ) from exc
        if not isinstance(parsed, dict):
            raise AppException(
                "Unexpected legal research output structure.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="ai_invalid_response",
            )
        return parsed

    def _call_gemini_rag_sync(self, api_key: str, prompt: str) -> Any:
        from google import genai
        from google.genai import types

        timeout_ms = max(1000, int(self._settings.gemini_timeout_seconds * 1000))
        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )
        return client.models.generate_content(
            model=self._settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=_RAG_SYSTEM_INSTRUCTION,
                response_mime_type="application/json",
                response_json_schema=_RAG_RESPONSE_SCHEMA,
                temperature=0.1,
                max_output_tokens=2048,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(
                    disable=True
                ),
            ),
        )

    async def list_sessions(
        self,
        claims: VerifiedJwtClaims,
        *,
        case_id: UUID | None = None,
        limit: int = 25,
    ) -> LegalResearchSessionListResponse:
        async with self._db.user_transaction(claims) as conn:
            items = await self._repo.list_sessions(conn, case_id=case_id, limit=limit)
            return LegalResearchSessionListResponse(items=items, total=len(items))

    async def get_session_detail(
        self, claims: VerifiedJwtClaims, *, session_id: UUID
    ) -> LegalResearchSessionDetail:
        async with self._db.user_transaction(claims) as conn:
            detail = await self._repo.get_session_detail(conn, session_id=session_id)
            if detail is None:
                raise AppException(
                    "Legal research session not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="research_session_not_found",
                )
            return detail
