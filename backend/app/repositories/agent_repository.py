from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import asyncpg

from app.schemas.agents import (
    AgentApprovalResponse,
    AgentRunResponse,
    AgentStructuredOutput,
    AgentToolTrace,
)

_STOP_WORDS = frozenset(
    {
        "the", "and", "for", "with", "that", "this", "from", "what", "which",
        "when", "where", "how", "does", "about", "into", "your", "have", "has",
        "will", "are", "was", "were", "can", "could", "should", "would", "any",
        "all", "please", "show", "find", "list", "give", "tell", "me", "my",
    }
)


def _build_or_tsquery(query: str) -> str | None:
    """Convert natural-language text into a safe OR tsquery string."""
    tokens = [
        tok
        for tok in re.findall(r"[a-zA-Z0-9]{2,}", query.lower())
        if tok not in _STOP_WORDS
    ]
    # Deduplicate while preserving order and cap length.
    unique = list(dict.fromkeys(tokens))[:10]
    if not unique:
        return None
    return " | ".join(unique)

_SENSITIVE_KEY_MARKERS = (
    "api_key",
    "apikey",
    "access_token",
    "refresh_token",
    "id_token",
    "secret",
    "password",
    "authorization",
    "dsn",
    "bearer",
    "service_role",
    "private_key",
)


def _is_sensitive_key(key: str) -> bool:
    low = key.lower()
    return low == "jwt" or any(marker in low for marker in _SENSITIVE_KEY_MARKERS)


def _sanitize_json_dict(data: dict[str, Any] | None) -> dict[str, Any]:
    if not data:
        return {}
    cleaned: dict[str, Any] = {}
    for k, v in data.items():
        if _is_sensitive_key(k):
            cleaned[k] = "[REDACTED]"
        elif isinstance(v, dict):
            cleaned[k] = _sanitize_json_dict(v)
        elif isinstance(v, list):
            cleaned[k] = [
                _sanitize_json_dict(item) if isinstance(item, dict) else item
                for item in v
            ]
        else:
            cleaned[k] = v
    return cleaned


def _parse_json(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except ValueError:
            return {}
    return {}


class AgentRepository:
    """Repository for FTS search (under RLS) and agent execution persistence."""

    # ------------------------------------------------------------------
    # Read-only FTS tools (MUST run inside user_transaction(claims))
    # ------------------------------------------------------------------

    async def search_case_documents_fts(
        self,
        conn: asyncpg.Connection,
        *,
        query: str,
        case_id: UUID | None = None,
        limit: int = 6,
    ) -> list[dict[str, Any]]:
        tsq = _build_or_tsquery(query)
        if not tsq:
            return []
        params: list[Any] = [tsq]
        case_clause = ""
        if case_id is not None:
            params.append(case_id)
            case_clause = f"AND dc.case_id = ${len(params)}"
        params.append(limit)
        rows = await conn.fetch(
            f"""
            SELECT dc.document_id, d.original_filename, d.case_id,
                   dc.page_start, dc.page_end,
                   left(dc.content, 500) AS snippet,
                   ts_rank(dc.content_tsv, to_tsquery('english', $1)) AS rank
            FROM public.document_chunks dc
            JOIN public.case_documents d
              ON d.firm_id = dc.firm_id AND d.case_id = dc.case_id AND d.id = dc.document_id
            WHERE dc.content_tsv @@ to_tsquery('english', $1)
              {case_clause}
            ORDER BY rank DESC
            LIMIT ${len(params)}
            """,
            *params,
        )
        return [
            {
                "document_id": str(r["document_id"]),
                "filename": r["original_filename"],
                "case_id": str(r["case_id"]),
                "page_start": r["page_start"],
                "page_end": r["page_end"],
                "snippet": r["snippet"],
            }
            for r in rows
        ]

    async def search_legal_references_fts(
        self,
        conn: asyncpg.Connection,
        *,
        query: str,
        limit: int = 6,
    ) -> list[dict[str, Any]]:
        cleaned = query.strip()
        if not cleaned:
            return []
        tsq = _build_or_tsquery(cleaned)
        results: list[dict[str, Any]] = []
        if tsq:
            rows = await conn.fetch(
                """
                SELECT ld.id AS legal_document_id, ld.title, ld.citation_string,
                       ld.jurisdiction, ld.court_name, ld.status,
                       ls.title AS source_title, ls.source_type,
                       lc.section_ref, lc.heading,
                       left(lc.content, 500) AS snippet,
                       ts_rank(lc.content_tsv, to_tsquery('english', $1)) AS rank
                FROM public.legal_document_chunks lc
                JOIN public.legal_documents ld ON ld.id = lc.legal_document_id
                JOIN public.legal_sources ls ON ls.id = ld.source_id
                WHERE lc.content_tsv @@ to_tsquery('english', $1)
                ORDER BY rank DESC
                LIMIT $2
                """,
                tsq,
                limit,
            )
            results = [
                {
                    "legal_document_id": str(r["legal_document_id"]),
                    "title": r["title"],
                    "citation": r["citation_string"],
                    "jurisdiction": r["jurisdiction"],
                    "court_name": r["court_name"],
                    "source_title": r["source_title"],
                    "source_type": r["source_type"],
                    "section_ref": r["section_ref"],
                    "heading": r["heading"],
                    "snippet": r["snippet"],
                }
                for r in rows
            ]
        # Fallback title/citation match if chunks haven't been indexed for a stored reference.
        if not results:
            like_rows = await conn.fetch(
                """
                SELECT ld.id AS legal_document_id, ld.title, ld.citation_string,
                       ld.jurisdiction, ld.court_name, ld.status,
                       ls.title AS source_title, ls.source_type
                FROM public.legal_documents ld
                JOIN public.legal_sources ls ON ls.id = ld.source_id
                WHERE ld.title ILIKE $1
                   OR COALESCE(ld.citation_string, '') ILIKE $1
                   OR ls.title ILIKE $1
                ORDER BY ld.updated_at DESC
                LIMIT $2
                """,
                f"%{cleaned}%",
                limit,
            )
            results = [
                {
                    "legal_document_id": str(r["legal_document_id"]),
                    "title": r["title"],
                    "citation": r["citation_string"],
                    "jurisdiction": r["jurisdiction"],
                    "court_name": r["court_name"],
                    "source_title": r["source_title"],
                    "source_type": r["source_type"],
                    "section_ref": None,
                    "heading": None,
                    "snippet": None,
                }
                for r in like_rows
            ]
        return results

    # ------------------------------------------------------------------
    # Authorized reads (MUST run inside user_transaction(claims))
    # ------------------------------------------------------------------

    async def list_runs(
        self,
        conn: asyncpg.Connection,
        *,
        case_id: UUID | None = None,
        document_id: UUID | None = None,
        limit: int = 30,
    ) -> list[AgentRunResponse]:
        conditions: list[str] = []
        params: list[Any] = []
        if case_id is not None:
            params.append(case_id)
            conditions.append(f"case_id = ${len(params)}")
        if document_id is not None:
            params.append(str(document_id))
            conditions.append(f"input_payload->>'document_id' = ${len(params)}")
        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        params.append(limit)
        rows = await conn.fetch(
            f"""
            SELECT * FROM public.agent_runs
            {where_sql}
            ORDER BY created_at DESC
            LIMIT ${len(params)}
            """,
            *params,
        )
        results: list[AgentRunResponse] = []
        for row in rows:
            results.append(await self._hydrate_run(conn, row))
        return results

    async def get_run(
        self, conn: asyncpg.Connection, *, run_id: UUID
    ) -> AgentRunResponse | None:
        row = await conn.fetchrow(
            "SELECT * FROM public.agent_runs WHERE id = $1", run_id
        )
        if row is None:
            return None
        return await self._hydrate_run(conn, row)

    async def list_approvals(
        self,
        conn: asyncpg.Connection,
        *,
        status: str | None = None,
        limit: int = 50,
    ) -> list[AgentApprovalResponse]:
        if status is not None:
            rows = await conn.fetch(
                """
                SELECT * FROM public.agent_approvals
                WHERE status = $1
                ORDER BY created_at DESC
                LIMIT $2
                """,
                status,
                limit,
            )
        else:
            rows = await conn.fetch(
                """
                SELECT * FROM public.agent_approvals
                ORDER BY created_at DESC
                LIMIT $1
                """,
                limit,
            )
        return [self._decode_approval(r) for r in rows]

    async def get_approval_row(
        self, conn: asyncpg.Connection, *, approval_id: UUID
    ) -> dict[str, Any] | None:
        row = await conn.fetchrow(
            "SELECT * FROM public.agent_approvals WHERE id = $1", approval_id
        )
        return dict(row) if row else None

    async def _hydrate_run(
        self, conn: asyncpg.Connection, row: asyncpg.Record
    ) -> AgentRunResponse:
        run_id = row["id"]
        input_payload = _parse_json(row["input_payload"])
        output_payload = _parse_json(row["output_payload"])
        try:
            structured = AgentStructuredOutput(**output_payload)
        except Exception:
            structured = AgentStructuredOutput(
                answer=str(output_payload.get("answer") or "No output recorded.")
            )

        tc_rows = await conn.fetch(
            """
            SELECT tool_name, status, duration_ms, tool_result_summary
            FROM public.agent_tool_calls
            WHERE run_id = $1
            ORDER BY called_at ASC
            """,
            run_id,
        )
        tool_calls = [
            AgentToolTrace(
                tool_name=t["tool_name"],
                status=t["status"],
                duration_ms=t["duration_ms"],
                summary=str(_parse_json(t["tool_result_summary"]).get("summary") or "") or None,
            )
            for t in tc_rows
        ]
        ap_rows = await conn.fetch(
            """
            SELECT * FROM public.agent_approvals
            WHERE run_id = $1
            ORDER BY created_at ASC
            """,
            run_id,
        )
        return AgentRunResponse(
            id=run_id,
            firm_id=row["firm_id"],
            case_id=row["case_id"],
            workflow_name=row["workflow_name"],
            agent_name=row["agent_name"],
            status=row["status"],
            user_message=str(input_payload.get("message") or ""),
            structured_output=structured,
            tool_calls=tool_calls,
            approvals=[self._decode_approval(a) for a in ap_rows],
            provider=row["provider"],
            model_name=row["model_name"],
            total_input_tokens=row["total_input_tokens"],
            total_output_tokens=row["total_output_tokens"],
            error_message=row["error_message"],
            created_at=row["created_at"],
            completed_at=row["completed_at"],
        )

    @staticmethod
    def _decode_approval(row: asyncpg.Record) -> AgentApprovalResponse:
        return AgentApprovalResponse(
            id=row["id"],
            run_id=row["run_id"],
            action_type=row["action_type"],
            action_summary=row["action_summary"],
            proposed_payload=_parse_json(row["proposed_payload"]),
            status=row["status"],
            decision_note=row["decision_note"],
            decided_at=row["decided_at"],
            created_at=row["created_at"],
        )

    # ------------------------------------------------------------------
    # Privileged orchestrator audit writes (system_transaction() only)
    # ------------------------------------------------------------------

    async def create_run(
        self,
        conn: asyncpg.Connection,
        *,
        firm_id: UUID,
        case_id: UUID | None,
        initiated_by: UUID,
        workflow_name: str,
        agent_name: str,
        user_message: str,
        provider: str,
        model_name: str,
        document_id: UUID | None = None,
    ) -> UUID:
        now = datetime.now(timezone.utc)
        payload: dict[str, Any] = {"message": user_message}
        if document_id is not None:
            payload["document_id"] = str(document_id)
        return await conn.fetchval(
            """
            INSERT INTO public.agent_runs (
                firm_id, case_id, initiated_by, workflow_name, agent_name,
                status, input_payload, provider, model_name, started_at
            )
            VALUES ($1, $2, $3, $4, $5, 'running', $6::jsonb, $7, $8, $9)
            RETURNING id
            """,
            firm_id,
            case_id,
            initiated_by,
            workflow_name,
            agent_name,
            json.dumps(_sanitize_json_dict(payload)),
            provider,
            model_name,
            now,
        )

    async def finalize_run(
        self,
        conn: asyncpg.Connection,
        *,
        run_id: UUID,
        agent_name: str,
        status: str,
        output_payload: dict[str, Any],
        input_tokens: int = 0,
        output_tokens: int = 0,
        error_message: str | None = None,
        research_session_id: UUID | None = None,
    ) -> None:
        now = datetime.now(timezone.utc)
        await conn.execute(
            """
            UPDATE public.agent_runs
            SET agent_name = $2,
                status = $3,
                output_payload = $4::jsonb,
                total_input_tokens = $5,
                total_output_tokens = $6,
                error_message = $7,
                completed_at = $8,
                research_session_id = COALESCE($9, research_session_id)
            WHERE id = $1
            """,
            run_id,
            agent_name,
            status,
            json.dumps(_sanitize_json_dict(output_payload)),
            max(0, input_tokens),
            max(0, output_tokens),
            error_message,
            now,
            research_session_id,
        )

    async def create_step(
        self,
        conn: asyncpg.Connection,
        *,
        firm_id: UUID,
        run_id: UUID,
        step_index: int,
        step_name: str,
        agent_name: str,
        status: str,
        input_summary: dict[str, Any] | None = None,
        output_summary: dict[str, Any] | None = None,
        duration_ms: int | None = None,
    ) -> UUID:
        now = datetime.now(timezone.utc)
        return await conn.fetchval(
            """
            INSERT INTO public.agent_steps (
                firm_id, run_id, step_index, step_name, agent_name,
                status, input_summary, output_summary,
                started_at, completed_at, duration_ms
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, $8::jsonb, $9, $9, $10)
            RETURNING id
            """,
            firm_id,
            run_id,
            step_index,
            step_name,
            agent_name,
            status,
            json.dumps(_sanitize_json_dict(input_summary)),
            json.dumps(_sanitize_json_dict(output_summary)),
            now,
            duration_ms,
        )

    async def create_tool_call(
        self,
        conn: asyncpg.Connection,
        *,
        firm_id: UUID,
        run_id: UUID,
        step_id: UUID | None,
        tool_name: str,
        tool_args: dict[str, Any],
        tool_result_summary: dict[str, Any],
        status: str,
        duration_ms: int | None = None,
        error_message: str | None = None,
    ) -> UUID:
        return await conn.fetchval(
            """
            INSERT INTO public.agent_tool_calls (
                firm_id, run_id, step_id, tool_name, tool_args,
                tool_result_summary, status, duration_ms, error_message
            )
            VALUES ($1, $2, $3, $4, $5::jsonb, $6::jsonb, $7, $8, $9)
            RETURNING id
            """,
            firm_id,
            run_id,
            step_id,
            tool_name,
            json.dumps(_sanitize_json_dict(tool_args)),
            json.dumps(_sanitize_json_dict(tool_result_summary)),
            status,
            duration_ms,
            error_message,
        )

    async def create_approval(
        self,
        conn: asyncpg.Connection,
        *,
        firm_id: UUID,
        run_id: UUID,
        step_id: UUID | None,
        requested_by: UUID,
        action_type: str,
        action_summary: str,
        proposed_payload: dict[str, Any],
    ) -> AgentApprovalResponse:
        row = await conn.fetchrow(
            """
            INSERT INTO public.agent_approvals (
                firm_id, run_id, step_id, requested_by,
                action_type, action_summary, proposed_payload, status
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, 'pending')
            RETURNING *
            """,
            firm_id,
            run_id,
            step_id,
            requested_by,
            action_type,
            action_summary,
            json.dumps(_sanitize_json_dict(proposed_payload)),
        )
        return self._decode_approval(row)

    async def decide_approval(
        self,
        conn: asyncpg.Connection,
        *,
        approval_id: UUID,
        decided_by: UUID,
        status: str,
        decision_note: str | None,
    ) -> AgentApprovalResponse:
        now = datetime.now(timezone.utc)
        row = await conn.fetchrow(
            """
            UPDATE public.agent_approvals
            SET status = $2,
                decided_by = $3,
                decided_at = $4,
                decision_note = $5
            WHERE id = $1
            RETURNING *
            """,
            approval_id,
            status,
            decided_by,
            now,
            decision_note,
        )
        return self._decode_approval(row)

    async def append_log(
        self,
        conn: asyncpg.Connection,
        *,
        firm_id: UUID,
        run_id: UUID,
        step_id: UUID | None,
        log_level: str,
        event_type: str,
        message: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        await conn.execute(
            """
            INSERT INTO public.agent_execution_logs (
                firm_id, run_id, step_id, log_level, event_type, message, metadata
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb)
            """,
            firm_id,
            run_id,
            step_id,
            log_level,
            event_type,
            message[:500],
            json.dumps(_sanitize_json_dict(metadata)),
        )

    async def update_run_status_after_approval(
        self,
        conn: asyncpg.Connection,
        *,
        run_id: UUID,
        new_status: str,
    ) -> None:
        await conn.execute(
            "UPDATE public.agent_runs SET status = $2 WHERE id = $1",
            run_id,
            new_status,
        )
