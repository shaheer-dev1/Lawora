from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.security import VerifiedJwtClaims
from app.database.connection import DatabaseManager
from app.repositories.agent_repository import AgentRepository
from app.repositories.case_repository import CaseRepository
from app.repositories.document_repository import DocumentRepository
from app.repositories.legal_research_repository import LegalResearchRepository
from app.repositories.schedule_repository import ScheduleRepository
from app.services.embedding_service import GeminiEmbeddingClient


# ---------------------------------------------------------------------------
# Validated tool input models (extra="forbid" blocks prompt-injected fields)
# ---------------------------------------------------------------------------


class _CaseIdArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: UUID


class _DocumentIdArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_id: UUID


class _SearchCaseDocsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(..., min_length=2, max_length=200)
    case_id: UUID | None = None
    limit: int = Field(default=6, ge=1, le=10)


class _UpcomingHearingsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: UUID | None = None
    date_from: str | None = None
    date_to: str | None = None
    limit: int = Field(default=15, ge=1, le=30)


class _PendingTasksArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: UUID | None = None
    limit: int = Field(default=20, ge=1, le=40)


class _PendingRemindersArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    limit: int = Field(default=20, ge=1, le=40)


class _CaseTasksArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: UUID | None = None
    limit: int = Field(default=20, ge=1, le=40)


class _OverdueTasksArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    limit: int = Field(default=20, ge=1, le=40)


class _SearchLegalRefsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(..., min_length=2, max_length=200)
    limit: int = Field(default=6, ge=1, le=10)


@dataclass(frozen=True)
class ToolExecutionResult:
    tool_name: str
    status: str  # succeeded | failed | blocked
    duration_ms: int
    data: dict[str, Any]
    summary: str
    error_message: str | None = None


ALLOWED_TOOL_NAMES = frozenset(
    {
        "get_case_details",
        "list_case_documents",
        "get_document_analysis",
        "search_case_documents",
        "get_upcoming_hearings",
        "get_case_tasks",
        "get_overdue_tasks",
        "get_pending_tasks",
        "get_pending_reminders",
        "search_legal_references",
    }
)


class ControlledToolRegistry:
    """Allowlisted read-only tool registry executing strictly inside `user_transaction(claims)`.

    - Reuses Phase 3, 4, and 5 repositories directly (no duplicate SQL or bypassed RLS).
    - No arbitrary SQL, no file paths, no external HTTP URLs.
    """

    def __init__(
        self,
        *,
        db_manager: DatabaseManager,
        case_repository: CaseRepository | None = None,
        document_repository: DocumentRepository | None = None,
        schedule_repository: ScheduleRepository | None = None,
        agent_repository: AgentRepository | None = None,
        legal_research_repository: LegalResearchRepository | None = None,
        embedding_client: GeminiEmbeddingClient | None = None,
    ) -> None:
        self._db_manager = db_manager
        self._cases = case_repository or CaseRepository()
        self._docs = document_repository or DocumentRepository()
        self._schedule = schedule_repository or ScheduleRepository()
        self._agents = agent_repository or AgentRepository()
        self._legal_research = legal_research_repository or LegalResearchRepository()
        self._embeddings = embedding_client

    async def execute(
        self,
        *,
        claims: VerifiedJwtClaims,
        tool_name: str,
        raw_args: dict[str, Any],
    ) -> ToolExecutionResult:
        started = time.perf_counter()
        if tool_name not in ALLOWED_TOOL_NAMES:
            return ToolExecutionResult(
                tool_name=tool_name,
                status="blocked",
                duration_ms=0,
                data={},
                summary=f"Tool '{tool_name}' is not permitted.",
                error_message="tool_not_allowed",
            )

        # Generate semantic embedding OUTSIDE any DB transaction so connections
        # never stay checked out while awaiting Gemini HTTP calls.
        legal_args: _SearchLegalRefsArgs | None = None
        query_embedding: list[float] | None = None
        retrieval_mode = "fts"
        if tool_name == "search_legal_references":
            try:
                legal_args = _SearchLegalRefsArgs(**raw_args)
            except ValidationError:
                return ToolExecutionResult(
                    tool_name=tool_name,
                    status="failed",
                    duration_ms=self._elapsed_ms(started),
                    data={},
                    summary="Invalid tool arguments.",
                    error_message="invalid_tool_arguments",
                )
            if self._embeddings is not None and self._embeddings.is_configured:
                try:
                    query_embedding = await self._embeddings.embed_query(legal_args.query)
                    retrieval_mode = "hybrid"
                except Exception:
                    query_embedding = None
                    retrieval_mode = "fts_fallback"

        try:
            async with self._db_manager.user_transaction(claims) as conn:
                if tool_name == "get_case_details":
                    args = _CaseIdArgs(**raw_args)
                    case = await self._cases.get_case(conn, case_id=args.case_id)
                    if case is None:
                        return self._not_found(tool_name, started, "Case not found or inaccessible.")
                    parties = await self._cases.list_case_parties(conn, case_id=args.case_id)
                    events = await self._cases.list_case_events(conn, case_id=args.case_id)
                    data = {
                        "case": case.model_dump(mode="json"),
                        "parties": [p.model_dump(mode="json") for p in parties[:15]],
                        "recent_events": [e.model_dump(mode="json") for e in events[:10]],
                    }
                    summary = f"Loaded case '{case.title}' ({len(parties)} parties, {len(events)} events)."

                elif tool_name == "list_case_documents":
                    args = _CaseIdArgs(**raw_args)
                    docs = await self._docs.list_case_documents(conn, case_id=args.case_id)
                    data = {
                        "documents": [
                            {
                                "id": str(d.id),
                                "filename": d.original_filename,
                                "category": d.document_category,
                                "processing_status": d.processing_status,
                                "page_count": d.page_count,
                                "latest_analysis_status": d.latest_analysis_status,
                                "text_preview": (d.extracted_text_preview or "")[:300],
                            }
                            for d in docs[:15]
                        ]
                    }
                    summary = f"Found {len(docs)} document(s)."

                elif tool_name == "get_document_analysis":
                    args = _DocumentIdArgs(**raw_args)
                    doc = await self._docs.get_document(conn, document_id=args.document_id)
                    if doc is None:
                        return self._not_found(tool_name, started, "Document not found or inaccessible.")
                    analysis = await self._docs.get_latest_completed_analysis(
                        conn, document_id=args.document_id, analysis_type="summary"
                    )
                    entities = (
                        await self._docs.list_extracted_entities(
                            conn, document_id=args.document_id, analysis_id=analysis.id
                        )
                        if analysis is not None
                        else []
                    )
                    # Include page-tagged extracted text from document_chunks so direct Q&A
                    # can answer specific paragraph/detail questions accurately.
                    chunk_rows = await conn.fetch(
                        """
                        SELECT page_start, page_end, content
                        FROM public.document_chunks
                        WHERE document_id = $1
                        ORDER BY chunk_index ASC
                        LIMIT 12
                        """,
                        args.document_id,
                    )
                    text_parts: list[str] = []
                    total_chars = 0
                    for r in chunk_rows:
                        p_start = r["page_start"]
                        p_end = r["page_end"]
                        if p_start and p_end and p_end != p_start:
                            tag = f"[Pages {p_start}-{p_end}]"
                        elif p_start:
                            tag = f"[Page {p_start}]"
                        else:
                            tag = "[Excerpt]"
                        piece = f"{tag}\n{r['content']}"
                        if total_chars + len(piece) > 10000:
                            remaining = max(0, 10000 - total_chars)
                            if remaining > 50:
                                text_parts.append(piece[:remaining] + "...[truncated]")
                            break
                        text_parts.append(piece)
                        total_chars += len(piece)
                    data = {
                        "document": {
                            "id": str(doc.id),
                            "filename": doc.original_filename,
                            "case_id": str(doc.case_id),
                            "category": doc.document_category,
                            "page_count": doc.page_count,
                            "processing_status": doc.processing_status,
                            "processing_error": doc.processing_error,
                            "ocr_used": doc.ocr_used,
                            "extracted_text": "\n\n".join(text_parts),
                        },
                        "saved_analysis": (
                            {
                                "summary": analysis.summary,
                                "structured_output": analysis.structured_output,
                                "model_name": analysis.model_name,
                            }
                            if analysis is not None
                            else None
                        ),
                        "entities": [
                            {"type": e.entity_type, "value": e.entity_value}
                            for e in entities[:40]
                        ],
                    }
                    summary = (
                        f"Loaded saved analysis and {len(text_parts)} text chunk(s) for '{doc.original_filename}'."
                        if analysis is not None
                        else f"Loaded {len(text_parts)} extracted text chunk(s) for '{doc.original_filename}'."
                    )

                elif tool_name == "search_case_documents":
                    args = _SearchCaseDocsArgs(**raw_args)
                    matches = await self._agents.search_case_documents_fts(
                        conn, query=args.query, case_id=args.case_id, limit=args.limit
                    )
                    data = {"matches": matches}
                    summary = f"Found {len(matches)} matching document chunk(s)."

                elif tool_name == "get_upcoming_hearings":
                    from datetime import datetime as _dt

                    args = _UpcomingHearingsArgs(**raw_args)
                    df = _dt.fromisoformat(args.date_from) if args.date_from else None
                    dt = _dt.fromisoformat(args.date_to) if args.date_to else None
                    scope = "all" if (df is not None or dt is not None) else "upcoming"
                    hearings, total = await self._schedule.list_hearings(
                        conn,
                        case_id=args.case_id,
                        scope=scope,
                        date_from=df,
                        date_to=dt,
                        limit=args.limit,
                    )
                    data = {
                        "total": total,
                        "date_from": args.date_from,
                        "date_to": args.date_to,
                        "hearings": [h.model_dump(mode="json") for h in hearings],
                    }
                    summary = f"Retrieved {len(hearings)} hearing(s)."

                elif tool_name == "get_case_tasks":
                    args = _CaseTasksArgs(**raw_args)
                    tasks, total = await self._schedule.list_tasks(
                        conn, case_id=args.case_id, limit=args.limit
                    )
                    data = {
                        "total": total,
                        "tasks": [t.model_dump(mode="json") for t in tasks],
                    }
                    summary = f"Retrieved {len(tasks)} task(s)."

                elif tool_name == "get_overdue_tasks":
                    args = _OverdueTasksArgs(**raw_args)
                    tasks, total = await self._schedule.list_tasks(
                        conn, due_bucket="overdue", limit=args.limit
                    )
                    data = {
                        "total": total,
                        "overdue_tasks": [t.model_dump(mode="json") for t in tasks],
                    }
                    summary = f"Found {len(tasks)} overdue task(s)."

                elif tool_name == "get_pending_tasks":
                    args = _PendingTasksArgs(**raw_args)
                    all_tasks, _ = await self._schedule.list_tasks(
                        conn, case_id=args.case_id, limit=args.limit
                    )
                    pending = [
                        t
                        for t in all_tasks
                        if t.status in ("todo", "in_progress", "blocked")
                    ]
                    data = {
                        "total": len(pending),
                        "pending_tasks": [t.model_dump(mode="json") for t in pending],
                    }
                    summary = f"Found {len(pending)} pending task(s)."

                elif tool_name == "get_pending_reminders":
                    args = _PendingRemindersArgs(**raw_args)
                    reminders = await self._schedule.list_reminders(
                        conn, status="pending"
                    )
                    bounded = reminders[: args.limit]
                    data = {
                        "total": len(reminders),
                        "delivery_mode": "in_app_only",
                        "pending_reminders": [r.model_dump(mode="json") for r in bounded],
                    }
                    summary = f"Found {len(reminders)} pending in-app reminder(s)."

                else:  # search_legal_references
                    assert legal_args is not None
                    matches = await self._legal_research.search_chunks_hybrid(
                        conn,
                        query_text=legal_args.query,
                        query_embedding=query_embedding,
                        limit=legal_args.limit,
                    )
                    refs = [
                        {
                            "legal_document_id": str(m.legal_document_id),
                            "legal_chunk_id": str(m.legal_chunk_id),
                            "title": m.title,
                            "citation": m.citation_string,
                            "jurisdiction": m.jurisdiction,
                            "court_name": m.court_name,
                            "source_title": m.source_title,
                            "source_type": m.source_type,
                            "authority_level": m.authority_level,
                            "section_ref": m.section_ref,
                            "heading": m.heading,
                            "snippet": m.snippet,
                            "retrieval_method": m.retrieval_method,
                            "relevance_score": m.hybrid_score,
                        }
                        for m in matches
                    ]
                    data = {
                        "retrieval_mode": retrieval_mode,
                        "legal_references": refs,
                    }
                    summary = (
                        f"Found {len(refs)} relevant legal reference(s) via {retrieval_mode} search."
                    )

        except ValidationError:
            return ToolExecutionResult(
                tool_name=tool_name,
                status="failed",
                duration_ms=self._elapsed_ms(started),
                data={},
                summary="Invalid tool arguments.",
                error_message="invalid_tool_arguments",
            )
        except Exception as exc:
            return ToolExecutionResult(
                tool_name=tool_name,
                status="failed",
                duration_ms=self._elapsed_ms(started),
                data={},
                summary="Tool execution failed.",
                error_message=type(exc).__name__,
            )

        return ToolExecutionResult(
            tool_name=tool_name,
            status="succeeded",
            duration_ms=self._elapsed_ms(started),
            data=data,
            summary=summary,
        )

    @staticmethod
    def _elapsed_ms(started: float) -> int:
        return max(0, int((time.perf_counter() - started) * 1000))

    def _not_found(
        self, tool_name: str, started: float, msg: str
    ) -> ToolExecutionResult:
        return ToolExecutionResult(
            tool_name=tool_name,
            status="failed",
            duration_ms=self._elapsed_ms(started),
            data={},
            summary=msg,
            error_message="not_found",
        )
