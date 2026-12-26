from __future__ import annotations

import json
from typing import Any
from uuid import UUID

import asyncpg

from app.schemas.documents import (
    DocumentAnalysisResponse,
    DocumentSummaryResponse,
    ExtractedEntityResponse,
)
from app.utils.pdf_extractor import ExtractedPageChunk

_DOCUMENT_SUMMARY_COLUMNS = """
    d.id, d.firm_id, d.case_id, d.uploaded_by, d.storage_bucket,
    d.original_filename, d.mime_type, d.file_size_bytes, d.page_count,
    d.document_category, d.processing_status, d.processing_error,
    d.ocr_used, d.extracted_text_preview, d.visibility,
    d.created_at, d.updated_at,
    (
        SELECT da.status
        FROM public.document_analyses da
        WHERE da.document_id = d.id
        ORDER BY da.created_at DESC
        LIMIT 1
    ) AS latest_analysis_status
"""

_ANALYSIS_COLUMNS = """
    id, firm_id, case_id, document_id, created_by, analysis_type,
    provider, model_name, prompt_version, status, summary,
    structured_output, input_tokens, output_tokens, error_message,
    created_at, updated_at
"""

_ENTITY_COLUMNS = """
    id, firm_id, case_id, document_id, analysis_id, entity_type,
    entity_value, normalized_value, context_snippet,
    verified_by, verified_at, created_at
"""


def _decode_analysis_row(
    row: asyncpg.Record, *, cached: bool = False
) -> DocumentAnalysisResponse:
    data = dict(row)
    raw = data.get("structured_output")
    if isinstance(raw, str):
        try:
            data["structured_output"] = json.loads(raw)
        except ValueError:
            data["structured_output"] = {}
    elif raw is None:
        data["structured_output"] = {}
    data["cached"] = cached
    return DocumentAnalysisResponse(**data)


class DocumentRepository:
    """SQL repository for case documents, chunks, analyses, and extracted entities."""

    async def can_manage_case(
        self, conn: asyncpg.Connection, *, firm_id: UUID, case_id: UUID
    ) -> bool:
        result = await conn.fetchval(
            "SELECT private.can_manage_case($1, $2)",
            firm_id,
            case_id,
        )
        return bool(result)

    async def list_case_documents(
        self, conn: asyncpg.Connection, *, case_id: UUID
    ) -> list[DocumentSummaryResponse]:
        rows = await conn.fetch(
            f"""
            SELECT {_DOCUMENT_SUMMARY_COLUMNS}
            FROM public.case_documents d
            WHERE d.case_id = $1
            ORDER BY d.created_at DESC
            """,
            case_id,
        )
        return [DocumentSummaryResponse(**dict(r)) for r in rows]

    async def get_document(
        self, conn: asyncpg.Connection, *, document_id: UUID
    ) -> DocumentSummaryResponse | None:
        row = await conn.fetchrow(
            f"""
            SELECT {_DOCUMENT_SUMMARY_COLUMNS}
            FROM public.case_documents d
            WHERE d.id = $1
            """,
            document_id,
        )
        return DocumentSummaryResponse(**dict(row)) if row else None

    async def get_document_storage_info(
        self, conn: asyncpg.Connection, *, document_id: UUID
    ) -> dict[str, Any] | None:
        row = await conn.fetchrow(
            """
            SELECT id, firm_id, case_id, storage_bucket, storage_path,
                   original_filename, mime_type
            FROM public.case_documents
            WHERE id = $1
            """,
            document_id,
        )
        return dict(row) if row else None

    async def delete_document_returning_storage(
        self, conn: asyncpg.Connection, *, document_id: UUID
    ) -> dict[str, Any] | None:
        row = await conn.fetchrow(
            """
            DELETE FROM public.case_documents
            WHERE id = $1
            RETURNING id, storage_bucket, storage_path
            """,
            document_id,
        )
        return dict(row) if row else None

    async def insert_document(
        self,
        conn: asyncpg.Connection,
        *,
        document_id: UUID,
        firm_id: UUID,
        case_id: UUID,
        uploaded_by: UUID,
        storage_bucket: str,
        storage_path: str,
        original_filename: str,
        mime_type: str,
        file_size_bytes: int,
        sha256_checksum: str,
        page_count: int,
        document_category: str,
        processing_status: str,
        processing_error: str | None,
        ocr_used: bool,
        extracted_text_preview: str | None,
        visibility: str,
    ) -> DocumentSummaryResponse:
        row = await conn.fetchrow(
            """
            INSERT INTO public.case_documents (
                id, firm_id, case_id, uploaded_by, storage_bucket, storage_path,
                original_filename, mime_type, file_size_bytes, sha256_checksum,
                page_count, document_category, processing_status, processing_error,
                ocr_used, extracted_text_preview, visibility
            )
            VALUES (
                $1, $2, $3, $4, $5, $6,
                $7, $8, $9, $10,
                $11, $12, $13, $14,
                $15, $16, $17
            )
            RETURNING id
            """,
            document_id,
            firm_id,
            case_id,
            uploaded_by,
            storage_bucket,
            storage_path,
            original_filename,
            mime_type,
            file_size_bytes,
            sha256_checksum,
            page_count,
            document_category,
            processing_status,
            processing_error,
            ocr_used,
            extracted_text_preview,
            visibility,
        )
        created = await self.get_document(conn, document_id=row["id"])
        assert created is not None
        return created

    async def update_processing_status(
        self,
        conn: asyncpg.Connection,
        *,
        document_id: UUID,
        processing_status: str,
        processing_error: str | None = None,
    ) -> None:
        await conn.execute(
            """
            UPDATE public.case_documents
            SET processing_status = $2,
                processing_error = $3
            WHERE id = $1
            """,
            document_id,
            processing_status,
            processing_error,
        )

    async def insert_chunks(
        self,
        conn: asyncpg.Connection,
        *,
        firm_id: UUID,
        case_id: UUID,
        document_id: UUID,
        chunks: list[ExtractedPageChunk],
    ) -> None:
        if not chunks:
            return
        await conn.executemany(
            """
            INSERT INTO public.document_chunks (
                firm_id, case_id, document_id, chunk_index, content,
                page_start, page_end, token_count
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            """,
            [
                (
                    firm_id,
                    case_id,
                    document_id,
                    chunk.chunk_index,
                    chunk.content,
                    chunk.page_start,
                    chunk.page_end,
                    chunk.token_count,
                )
                for chunk in chunks
            ],
        )

    async def count_chunks(
        self, conn: asyncpg.Connection, *, document_id: UUID
    ) -> int:
        count = await conn.fetchval(
            "SELECT count(*) FROM public.document_chunks WHERE document_id = $1",
            document_id,
        )
        return int(count or 0)

    async def get_document_text(
        self, conn: asyncpg.Connection, *, document_id: UUID
    ) -> str:
        rows = await conn.fetch(
            """
            SELECT content
            FROM public.document_chunks
            WHERE document_id = $1
            ORDER BY chunk_index ASC
            """,
            document_id,
        )
        return "\n\n".join(str(r["content"]) for r in rows if r["content"]).strip()

    # ------------------------------------------------------------------
    # Analyses & Entities
    # ------------------------------------------------------------------

    async def get_latest_completed_analysis(
        self,
        conn: asyncpg.Connection,
        *,
        document_id: UUID,
        analysis_type: str,
    ) -> DocumentAnalysisResponse | None:
        row = await conn.fetchrow(
            f"""
            SELECT {_ANALYSIS_COLUMNS}
            FROM public.document_analyses
            WHERE document_id = $1
              AND analysis_type = $2
              AND status = 'completed'
            ORDER BY created_at DESC
            LIMIT 1
            """,
            document_id,
            analysis_type,
        )
        return _decode_analysis_row(row, cached=True) if row else None

    async def list_document_analyses(
        self, conn: asyncpg.Connection, *, document_id: UUID
    ) -> list[DocumentAnalysisResponse]:
        rows = await conn.fetch(
            f"""
            SELECT {_ANALYSIS_COLUMNS}
            FROM public.document_analyses
            WHERE document_id = $1
            ORDER BY created_at DESC
            """,
            document_id,
        )
        return [_decode_analysis_row(r) for r in rows]

    async def list_extracted_entities(
        self,
        conn: asyncpg.Connection,
        *,
        document_id: UUID,
        analysis_id: UUID | None = None,
    ) -> list[ExtractedEntityResponse]:
        if analysis_id is not None:
            rows = await conn.fetch(
                f"""
                SELECT {_ENTITY_COLUMNS}
                FROM public.extracted_entities
                WHERE document_id = $1 AND analysis_id = $2
                ORDER BY entity_type ASC, entity_value ASC
                """,
                document_id,
                analysis_id,
            )
        else:
            rows = await conn.fetch(
                f"""
                SELECT {_ENTITY_COLUMNS}
                FROM public.extracted_entities
                WHERE document_id = $1
                ORDER BY entity_type ASC, entity_value ASC
                """,
                document_id,
            )
        return [ExtractedEntityResponse(**dict(r)) for r in rows]

    async def insert_analysis(
        self,
        conn: asyncpg.Connection,
        *,
        firm_id: UUID,
        case_id: UUID,
        document_id: UUID,
        created_by: UUID,
        analysis_type: str,
        provider: str,
        model_name: str,
        prompt_version: str,
        status: str,
        summary: str | None = None,
        structured_output: dict[str, Any] | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        error_message: str | None = None,
    ) -> DocumentAnalysisResponse:
        row = await conn.fetchrow(
            f"""
            INSERT INTO public.document_analyses (
                firm_id, case_id, document_id, created_by, analysis_type,
                provider, model_name, prompt_version, status, summary,
                structured_output, input_tokens, output_tokens, error_message
            )
            VALUES (
                $1, $2, $3, $4, $5,
                $6, $7, $8, $9, $10,
                $11::jsonb, $12, $13, $14
            )
            RETURNING {_ANALYSIS_COLUMNS}
            """,
            firm_id,
            case_id,
            document_id,
            created_by,
            analysis_type,
            provider,
            model_name,
            prompt_version,
            status,
            summary,
            json.dumps(structured_output or {}),
            input_tokens,
            output_tokens,
            error_message,
        )
        return _decode_analysis_row(row, cached=False)

    async def replace_analysis_entities(
        self,
        conn: asyncpg.Connection,
        *,
        firm_id: UUID,
        case_id: UUID,
        document_id: UUID,
        analysis_id: UUID,
        entities: list[dict[str, Any]],
    ) -> None:
        if not entities:
            return
        await conn.executemany(
            """
            INSERT INTO public.extracted_entities (
                firm_id, case_id, document_id, analysis_id,
                entity_type, entity_value, normalized_value, context_snippet
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            """,
            [
                (
                    firm_id,
                    case_id,
                    document_id,
                    analysis_id,
                    ent["entity_type"],
                    ent["entity_value"],
                    ent.get("normalized_value"),
                    ent.get("context_snippet"),
                )
                for ent in entities
            ],
        )
