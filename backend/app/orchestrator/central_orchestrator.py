from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

import asyncpg
from fastapi import status

from app.agents.specialized_agents import (
    GeminiAgentClient,
    build_references_from_tools,
    detect_scheduling_conflicts,
)
from app.agents.tool_registry import ControlledToolRegistry, ToolExecutionResult
from app.config.settings import Settings
from app.core.exceptions import AppException
from app.core.security import VerifiedJwtClaims
from app.database.connection import DatabaseManager
from app.repositories.agent_repository import AgentRepository
from app.repositories.case_repository import CaseRepository
from app.repositories.document_repository import DocumentRepository
from app.repositories.legal_research_repository import LegalResearchRepository
from app.repositories.schedule_repository import ScheduleRepository
from app.schemas.agents import (
    AgentApprovalListResponse,
    AgentApprovalResponse,
    AgentName,
    AgentRunListResponse,
    AgentRunResponse,
)
from app.schemas.legal_research import HybridLegalMatch, LegalCitationItem
from app.services.document_service import DocumentService
from app.services.embedding_service import GeminiEmbeddingClient

logger = logging.getLogger("casediary.orchestrator")

MAX_TOOL_CALLS_PER_RUN = 5
MAX_MULTI_AGENT_TOOL_CALLS = 8


def detect_required_agents(
    message: str,
    *,
    has_document_id: bool = False,
) -> list[AgentName]:
    """Identify ALL specialized agents required for a single- or multi-intent request.

    - Returns a single agent for focused questions (fast 1-agent path).
    - Returns multiple agents in execution order for compound requests such as:
      "Mere case ki details check karo, uploaded documents analyze karo aur next
       hearing se pehle mujhe kya prepare karna chahiye batao."
    """
    if has_document_id:
        return ["document_intelligence"]

    text = message.lower()
    agents: list[AgentName] = []

    wants_docs = any(
        kw in text
        for kw in (
            "document",
            "documents",
            "uploaded",
            "pdf",
            "judgment",
            "judgement",
            "court order",
            "order pdf",
            "analyze",
            "analyse",
            "summarize",
            "khulasa",
            "samjhao",
            "mein kya",
            "kya likha",
            "important points",
            "extracted",
            "affidavit",
            "agreement",
            "clause",
        )
    )
    wants_legal = any(
        kw in text
        for kw in (
            "legal provision",
            "legal provisions",
            "contract breach",
            "breach of contract",
            "statute",
            "section ",
            "article ",
            "precedent",
            "citation",
            "case law",
            "legal research",
            "law says",
            "provision",
            "constitution",
            "limitation act",
            "specific relief",
            "cpc ",
            "order vii",
            "order xxxix",
            "qanoon",
            "qanooni",
            "dafa",
            "act ",
            "cheque bounce",
            "489-f",
            "22-a",
            "second fir",
            "bail",
            "zamanat",
            "khula",
            "talaq",
            "eviction",
            "tenant",
            "arbitration",
            "qanun",
            "attestation",
            "peca",
            "cyber stalking",
            "res judicata",
            "12(2)",
            "plaint",
            "limitation",
            "saza",
            "fundamental right",
            "writ jurisdiction",
            "article 199",
            "injunction",
        )
    )
    wants_deadline = any(
        kw in text
        for kw in (
            "hearing",
            "hearings",
            "deadline",
            "deadlines",
            "overdue",
            "schedule",
            "calendar",
            "conflict",
            "upcoming",
            "next hearing",
            "next week",
            "this week",
            "agla hafta",
            "aglay haftay",
            "agle hafte",
            "tarikh",
            "tareekh",
            "reminder",
            "reminders",
            "due date",
        )
    ) or (
        "task" in text
        and not any(
            d in text for d in ("draft", "case plan", "plan my case", "prepare")
        )
    )
    wants_planning = any(
        kw in text
        for kw in (
            "draft",
            "case plan",
            "case summary",
            "next step",
            "next steps",
            "prepare",
            "tayari",
            "taiyari",
            "strategy",
            "prepare letter",
            "legal notice",
            "notice draft",
            "reply draft",
            "application draft",
            "plan my case",
            "outline",
            "petition draft",
            "tajweez",
        )
    )

    if wants_docs:
        agents.append("document_intelligence")
    if wants_legal:
        agents.append("legal_research")
    if wants_deadline:
        agents.append("deadline_monitoring")
    if wants_planning:
        agents.append("case_planning_drafting")

    if not agents:
        # Check plain "contract" / "pending" fallback when no primary bucket matched
        if "pending" in text or "task" in text:
            return ["deadline_monitoring"]
        return ["case_planning_drafting"]
    return agents


def parse_schedule_window(
    message: str, *, now: datetime | None = None
) -> tuple[str | None, datetime | None, datetime | None]:
    """Deterministically resolve English & Roman Urdu relative schedule windows."""
    ref = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    day_start = ref.replace(hour=0, minute=0, second=0, microsecond=0)
    text = message.lower()

    if any(k in text for k in ("today", "aaj")):
        return "today", day_start, day_start + timedelta(days=1) - timedelta(seconds=1)
    if any(k in text for k in ("tomorrow", " kal " , "kal ki", "kal ka")):
        tm = day_start + timedelta(days=1)
        return "tomorrow", tm, tm + timedelta(days=1) - timedelta(seconds=1)
    if any(
        k in text
        for k in (
            "next week",
            "agla hafta",
            "aglay haftay",
            "agley haftay",
            "agle hafte",
            "next 7 days",
            "aglay 7 din",
            "agle 7 din",
        )
    ):
        return "next_7_days", ref, day_start + timedelta(days=8) - timedelta(seconds=1)
    if any(k in text for k in ("this week", "is hafta", "is haftay", "is hafte")):
        return "this_week", day_start, day_start + timedelta(days=7) - timedelta(seconds=1)
    if any(k in text for k in ("next month", "agla mahina", "aglay mahinay", "next 30 days")):
        return "next_30_days", ref, day_start + timedelta(days=31) - timedelta(seconds=1)
    return None, None, None


def route_intent(message: str) -> AgentName:
    """Deterministic intent router picking one of the four specialized agents.

    Priority notes:
    - Explicit drafting/planning intent is checked BEFORE deadline keywords so
      requests like "Draft a case plan and propose creating a follow-up task"
      route to `case_planning_drafting` instead of `deadline_monitoring`.
    """
    text = message.lower()

    if any(
        kw in text
        for kw in (
            "draft",
            "case plan",
            "case summary",
            "next step",
            "next steps",
            "strategy",
            "prepare letter",
            "legal notice",
            "notice draft",
            "reply draft",
            "application draft",
            "plan my case",
            "outline",
            "petition draft",
            "tajweez",
        )
    ):
        return "case_planning_drafting"

    if any(
        kw in text
        for kw in (
            "legal provision",
            "legal provisions",
            "contract breach",
            "breach of contract",
            "statute",
            "section ",
            "article ",
            "precedent",
            "citation",
            "case law",
            "legal research",
            "law says",
            "provision",
            "constitution",
            "limitation act",
            "specific relief",
            "cpc ",
            "order vii",
            "order xxxix",
            "qanoon",
            "qanooni",
            "dafa",
            "act ",
            "cheque bounce",
            "489-f",
            "22-a",
            "second fir",
            "bail",
            "zamanat",
            "khula",
            "talaq",
            "eviction",
            "tenant",
            "arbitration",
            "qanun",
            "attestation",
            "peca",
            "cyber stalking",
            "res judicata",
            "12(2)",
            "plaint",
            "limitation",
            "saza",
            "fundamental right",
            "writ jurisdiction",
            "article 199",
            "injunction",
        )
    ):
        return "legal_research"

    if any(
        kw in text
        for kw in (
            "document",
            "pdf",
            "upload",
            "judgment",
            "judgement",
            "court order",
            "order pdf",
            "summary of",
            "summarize",
            "khulasa",
            "samjhao",
            "mein kya",
            "kya likha",
            "important points",
            "obligation",
            "extracted",
            "contract",
            "affidavit",
            "agreement",
            "clause",
        )
    ):
        return "document_intelligence"

    if any(
        kw in text
        for kw in (
            "hearing",
            "hearings",
            "deadline",
            "deadlines",
            "overdue",
            "schedule",
            "calendar",
            "conflict",
            "upcoming",
            "task",
            "tasks",
            "reminder",
            "reminders",
            "due date",
            "next week",
            "this week",
            "agla hafta",
            "aglay haftay",
            "agle hafte",
            "tarikh",
            "tareekh",
            "pending",
        )
    ):
        return "deadline_monitoring"

    return "case_planning_drafting"


class CentralOrchestrator:
    """Central bounded orchestrator routing user requests to 4 specialized agents.

    Security & scope invariants:
    - Authorizes target `case_id` and resolves `firm_id` inside `user_transaction(claims)`.
    - Executes all read-only tools inside `user_transaction(claims)` (max 4 tools per run).
    - Fails honestly with `503 ai_not_configured` if `GEMINI_API_KEY` is missing.
    - Never auto-executes writes; creates `agent_approvals` rows requiring explicit confirmation.
    """

    def __init__(
        self,
        *,
        settings: Settings,
        db_manager: DatabaseManager,
        llm_client: GeminiAgentClient | None = None,
        tool_registry: ControlledToolRegistry | None = None,
        agent_repository: AgentRepository | None = None,
        case_repository: CaseRepository | None = None,
        document_repository: DocumentRepository | None = None,
        schedule_repository: ScheduleRepository | None = None,
        document_service: DocumentService | None = None,
        legal_research_repository: LegalResearchRepository | None = None,
        embedding_client: GeminiEmbeddingClient | None = None,
    ) -> None:
        self._settings = settings
        self._db_manager = db_manager
        self._llm = llm_client or GeminiAgentClient(settings)
        self._cases = case_repository or CaseRepository()
        self._docs = document_repository or DocumentRepository()
        self._schedule = schedule_repository or ScheduleRepository()
        self._repo = agent_repository or AgentRepository()
        self._doc_service = document_service
        self._legal_research = legal_research_repository or LegalResearchRepository()
        self._embeddings = embedding_client or GeminiEmbeddingClient(settings)
        self._tools = tool_registry or ControlledToolRegistry(
            db_manager=db_manager,
            case_repository=self._cases,
            document_repository=self._docs,
            schedule_repository=self._schedule,
            agent_repository=self._repo,
            legal_research_repository=self._legal_research,
            embedding_client=self._embeddings,
        )

    def _plan_tool_calls(
        self,
        *,
        agent_name: AgentName,
        message: str,
        case_id: UUID | None,
        document_id: UUID | None = None,
    ) -> list[tuple[str, dict[str, Any]]]:
        planned: list[tuple[str, dict[str, Any]]] = []
        if agent_name == "document_intelligence":
            if document_id is not None:
                planned.append(("get_document_analysis", {"document_id": str(document_id)}))
            if case_id is not None:
                planned.append(("get_case_details", {"case_id": str(case_id)}))
                if document_id is None:
                    planned.append(("list_case_documents", {"case_id": str(case_id)}))
            if document_id is None:
                planned.append(
                    (
                        "search_case_documents",
                        {
                            "query": message[:120],
                            **({"case_id": str(case_id)} if case_id else {}),
                            "limit": 5,
                        },
                    )
                )

        elif agent_name == "legal_research":
            planned.append(("search_legal_references", {"query": message[:120], "limit": 6}))
            if case_id is not None:
                planned.append(("get_case_details", {"case_id": str(case_id)}))
                planned.append(
                    (
                        "search_case_documents",
                        {"query": message[:120], "case_id": str(case_id), "limit": 4},
                    )
                )

        elif agent_name == "deadline_monitoring":
            _label, w_from, w_to = parse_schedule_window(message)
            hearing_args: dict[str, Any] = {"limit": 20}
            if case_id is not None:
                hearing_args["case_id"] = str(case_id)
            if w_from is not None and w_to is not None:
                hearing_args["date_from"] = w_from.isoformat()
                hearing_args["date_to"] = w_to.isoformat()
            planned.append(("get_upcoming_hearings", hearing_args))
            planned.append(("get_overdue_tasks", {"limit": 20}))
            planned.append(
                (
                    "get_pending_tasks",
                    {**({"case_id": str(case_id)} if case_id else {}), "limit": 20},
                )
            )
            planned.append(("get_pending_reminders", {"limit": 20}))
            if case_id is not None:
                planned.append(("get_case_details", {"case_id": str(case_id)}))

        else:  # case_planning_drafting
            if case_id is not None:
                planned.append(("get_case_details", {"case_id": str(case_id)}))
                planned.append(("list_case_documents", {"case_id": str(case_id)}))
                planned.append(("get_upcoming_hearings", {"case_id": str(case_id), "limit": 10}))
                planned.append(("get_case_tasks", {"case_id": str(case_id), "limit": 10}))
            else:
                planned.append(("get_upcoming_hearings", {"limit": 10}))
                planned.append(("get_overdue_tasks", {"limit": 10}))

        return planned[:MAX_TOOL_CALLS_PER_RUN]

    async def handle_chat(
        self,
        claims: VerifiedJwtClaims,
        *,
        message: str,
        case_id: UUID | None = None,
        document_id: UUID | None = None,
    ) -> AgentRunResponse:
        # 1. Fail honestly before creating run rows if Gemini API key is missing.
        if not self._llm.is_configured:
            raise AppException(
                "Gemini API is not configured on the backend. Set GEMINI_API_KEY in backend/.env to use the AI Assistant.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="ai_not_configured",
            )

        # 2. Authorize target document / case / workspace under RLS.
        resolved_case_id = case_id
        needs_doc_auto_analysis = False
        async with self._db_manager.user_transaction(claims) as conn:
            if document_id is not None:
                doc = await self._docs.get_document(conn, document_id=document_id)
                if doc is None:
                    raise AppException(
                        "Document not found in your workspace.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="document_not_found",
                    )
                firm_id = doc.firm_id
                resolved_case_id = doc.case_id
                needs_doc_auto_analysis = (
                    doc.latest_analysis_status != "completed"
                    and doc.processing_status == "ready"
                )
            elif case_id is not None:
                case = await self._cases.get_case(conn, case_id=case_id)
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
                        "No active workspace found for this account.",
                        status_code=status.HTTP_409_CONFLICT,
                        code="workspace_not_initialized",
                    )

        # If user targets an uploaded PDF that has no saved Phase 4 analysis yet,
        # attempt one automatic analysis so structured facts/entities are saved and reused.
        if needs_doc_auto_analysis and document_id is not None and self._doc_service is not None:
            try:
                await self._doc_service.analyze_document(
                    claims, document_id=document_id, force=False
                )
            except AppException as exc:
                logger.warning(
                    "doc_auto_analysis_skipped",
                    extra={"code": exc.code, "status_code": exc.status_code},
                )

        # 3. Multi-agent intent planning.
        selected_agents = detect_required_agents(
            message, has_document_id=document_id is not None
        )
        is_multi_agent = len(selected_agents) > 1
        primary_agent: AgentName = (
            "orchestrator" if is_multi_agent else selected_agents[0]
        )
        workflow_name = (
            "multi_agent_orchestration"
            if is_multi_agent
            else f"phase6_{selected_agents[0]}"
        )

        async with self._db_manager.system_transaction() as conn:
            run_id = await self._repo.create_run(
                conn,
                firm_id=firm_id,
                case_id=resolved_case_id,
                initiated_by=claims.sub,
                workflow_name=workflow_name,
                agent_name=primary_agent,
                user_message=message,
                provider=self._settings.ai_provider,
                model_name=self._llm.model_name,
                document_id=document_id,
            )
            step_route_id = await self._repo.create_step(
                conn,
                firm_id=firm_id,
                run_id=run_id,
                step_index=0,
                step_name="route_intent",
                agent_name="orchestrator",
                status="completed",
                input_summary={
                    "has_case_id": resolved_case_id is not None,
                    "has_document_id": document_id is not None,
                },
                output_summary={
                    "selected_agent": primary_agent,
                    "delegated_agents": selected_agents,
                    "multi_agent": is_multi_agent,
                },
            )
            await self._repo.append_log(
                conn,
                firm_id=firm_id,
                run_id=run_id,
                step_id=step_route_id,
                log_level="INFO",
                event_type="intent_routed",
                message=f"Delegated to {', '.join(selected_agents)}.",
            )

        # 4. Bounded controlled tool execution strictly under user_transaction(claims).
        # Deduplicate identical tool calls across agents while keeping per-agent context!
        all_tool_results: list[ToolExecutionResult] = []
        cached_by_sig: dict[tuple[str, str], ToolExecutionResult] = {}
        agent_contexts: dict[str, dict[str, Any]] = {}
        per_agent_traces: list[tuple[AgentName, list[tuple[str, dict[str, Any], ToolExecutionResult]]]] = []
        tool_cap = MAX_MULTI_AGENT_TOOL_CALLS if is_multi_agent else MAX_TOOL_CALLS_PER_RUN

        for ag in selected_agents:
            ag_planned = self._plan_tool_calls(
                agent_name=ag,
                message=message,
                case_id=resolved_case_id,
                document_id=document_id if ag == "document_intelligence" else None,
            )
            ag_tools_data: dict[str, Any] = {}
            ag_trace: list[tuple[str, dict[str, Any], ToolExecutionResult]] = []

            for tool_name, tool_args in ag_planned:
                sig = (tool_name, str(sorted(tool_args.items())))
                if sig in cached_by_sig:
                    res = cached_by_sig[sig]
                elif len(cached_by_sig) >= tool_cap:
                    continue
                else:
                    res = await self._tools.execute(
                        claims=claims, tool_name=tool_name, raw_args=tool_args
                    )
                    cached_by_sig[sig] = res
                    all_tool_results.append(res)
                if res.status == "succeeded":
                    ag_tools_data[tool_name] = res.data
                ag_trace.append((tool_name, tool_args, res))

            # Auto-fetch 1 saved Phase 4 doc analysis for doc/planning agents (zero extra Gemini extraction!)
            if (
                ag in ("document_intelligence", "case_planning_drafting")
                and document_id is None
                and len(cached_by_sig) < tool_cap
                and "get_document_analysis" not in ag_tools_data
            ):
                docs_list = ag_tools_data.get("list_case_documents", {}).get("documents") or []
                analyzed = next(
                    (d for d in docs_list if d.get("latest_analysis_status") == "completed"),
                    docs_list[0] if docs_list else None,
                )
                if analyzed and analyzed.get("id"):
                    extra_args = {"document_id": analyzed["id"]}
                    sig = ("get_document_analysis", str(sorted(extra_args.items())))
                    if sig in cached_by_sig:
                        extra = cached_by_sig[sig]
                    else:
                        extra = await self._tools.execute(
                            claims=claims,
                            tool_name="get_document_analysis",
                            raw_args=extra_args,
                        )
                        cached_by_sig[sig] = extra
                        all_tool_results.append(extra)
                    if extra.status == "succeeded":
                        ag_tools_data["get_document_analysis"] = extra.data
                    ag_trace.append(("get_document_analysis", extra_args, extra))

            if ag == "deadline_monitoring":
                h_list = ag_tools_data.get("get_upcoming_hearings", {}).get("hearings") or []
                ag_tools_data["detected_scheduling_conflicts"] = detect_scheduling_conflicts(h_list)
                w_label, w_from, w_to = parse_schedule_window(message)
                ag_tools_data["current_datetime_utc"] = datetime.now(timezone.utc).isoformat()
                if w_label is not None:
                    ag_tools_data["requested_window"] = {
                        "label": w_label,
                        "date_from": w_from.isoformat() if w_from else None,
                        "date_to": w_to.isoformat() if w_to else None,
                    }

            agent_contexts[ag] = ag_tools_data
            per_agent_traces.append((ag, ag_trace))

        if is_multi_agent:
            context: dict[str, Any] = {
                "delegated_agents": selected_agents,
                "agent_contexts": agent_contexts,
                "current_datetime_utc": datetime.now(timezone.utc).isoformat(),
            }
        else:
            only = selected_agents[0]
            context = {
                "selected_agent": only,
                "tools": {
                    k: v
                    for k, v in agent_contexts[only].items()
                    if k not in ("detected_scheduling_conflicts", "current_datetime_utc", "requested_window")
                },
            }
            for meta_key in ("detected_scheduling_conflicts", "current_datetime_utc", "requested_window"):
                if meta_key in agent_contexts[only]:
                    context[meta_key] = agent_contexts[only][meta_key]

        references = build_references_from_tools(all_tool_results)

        # Persist one audit step per delegated agent + its tool calls.
        async with self._db_manager.system_transaction() as conn:
            step_idx = 1
            for ag, ag_trace in per_agent_traces:
                step_id = await self._repo.create_step(
                    conn,
                    firm_id=firm_id,
                    run_id=run_id,
                    step_index=step_idx,
                    step_name=f"delegate_{ag}" if is_multi_agent else "execute_tools",
                    agent_name=ag,
                    status="completed",
                    input_summary={"tool_count": len(ag_trace)},
                    output_summary={"tools": [t[0] for t in ag_trace]},
                )
                step_idx += 1
                for t_name, t_args, t_res in ag_trace:
                    await self._repo.create_tool_call(
                        conn,
                        firm_id=firm_id,
                        run_id=run_id,
                        step_id=step_id,
                        tool_name=t_name,
                        tool_args=t_args,
                        tool_result_summary={"summary": t_res.summary},
                        status=t_res.status,
                        duration_ms=t_res.duration_ms,
                        error_message=t_res.error_message,
                    )

        # 5. Single economical Gemini call synthesizing either 1 agent or all delegated agents.
        try:
            llm_output = await self._llm.generate_agent_response(
                agent_name=primary_agent,
                user_message=message,
                tool_context=context,
                references=references,
            )
        except AppException as exc:
            async with self._db_manager.system_transaction() as conn:
                await self._repo.finalize_run(
                    conn,
                    run_id=run_id,
                    agent_name=primary_agent,
                    status="failed",
                    output_payload={"answer": exc.message},
                    error_message=exc.message,
                )
                await self._repo.append_log(
                    conn,
                    firm_id=firm_id,
                    run_id=run_id,
                    step_id=None,
                    log_level="ERROR",
                    event_type="llm_failed",
                    message=exc.code,
                )
            raise

        llm_output.structured.delegated_agents = list(selected_agents)

        # Allow approval-gated action proposals when the prompt requests task/reminder/note creation or next-step action.
        _msg_low = message.lower()
        user_requested_action = any(
            kw in _msg_low
            for kw in (
                "create ",
                "add ",
                "save ",
                "propose",
                "remind",
                "make a task",
                "set a reminder",
                "follow-up task",
                "next step",
                "case plan",
                "suggest karo",
            )
        )
        can_propose = any(
            ag in ("deadline_monitoring", "case_planning_drafting")
            for ag in selected_agents
        )
        effective_action = (
            llm_output.proposed_action
            if (
                llm_output.proposed_action is not None
                and can_propose
                and user_requested_action
            )
            else None
        )

        # 6. Persist output, optional linked research session, + optional pending human-approval action.
        final_status = "awaiting_approval" if effective_action else "completed"
        linked_session_id: UUID | None = None
        async with self._db_manager.system_transaction() as conn:
            if "legal_research" in selected_agents:
                raw_refs = (
                    agent_contexts.get("legal_research", {})
                    .get("search_legal_references", {})
                    .get("legal_references")
                    or []
                )
                saved_matches: list[HybridLegalMatch] = []
                saved_citations: list[LegalCitationItem] = []
                for ref in raw_refs:
                    try:
                        doc_uuid = UUID(str(ref.get("legal_document_id") or ""))
                        chunk_uuid = UUID(str(ref.get("legal_chunk_id") or ""))
                    except ValueError:
                        continue
                    method = str(ref.get("retrieval_method") or "hybrid")
                    if method not in ("vector", "fts", "hybrid"):
                        method = "fts"
                    score = float(ref.get("relevance_score") or 0.0)
                    cit_text = str(
                        ref.get("citation") or ref.get("title") or "Legal Reference"
                    )
                    sec = str(ref.get("section_ref") or "").strip() or None
                    snip = str(ref.get("snippet") or "")
                    saved_matches.append(
                        HybridLegalMatch(
                            legal_document_id=doc_uuid,
                            legal_chunk_id=chunk_uuid,
                            source_id=doc_uuid,
                            title=str(ref.get("title") or "Legal Reference"),
                            citation_string=cit_text,
                            source_title=str(ref.get("source_title") or ""),
                            source_type=str(ref.get("source_type") or "statute"),
                            authority_level=str(ref.get("authority_level") or "statutory"),
                            jurisdiction=str(ref.get("jurisdiction") or "Pakistan"),
                            court_name=ref.get("court_name"),
                            section_ref=sec,
                            heading=ref.get("heading"),
                            snippet=snip,
                            retrieval_method=method,  # type: ignore[arg-type]
                            hybrid_score=score,
                        )
                    )
                    saved_citations.append(
                        LegalCitationItem(
                            legal_document_id=doc_uuid,
                            legal_chunk_id=chunk_uuid,
                            title=str(ref.get("title") or "Legal Reference"),
                            citation_text=cit_text,
                            section_ref=sec,
                            quoted_excerpt=snip[:400],
                            verification_status="verified",
                            retrieval_method=method,
                            relevance_score=score,
                        )
                    )
                ans_low = llm_output.structured.answer.lower()
                no_match_in_answer = any(
                    marker in ans_low
                    for marker in (
                        "does not contain",
                        "does not currently contain",
                        "no matching",
                        "nahi mila",
                        "maujood nahi",
                    )
                )
                if no_match_in_answer:
                    saved_citations = []
                linked_session_id = await self._legal_research.save_research_session(
                    conn,
                    firm_id=firm_id,
                    owner_user_id=claims.sub,
                    case_id=resolved_case_id,
                    query_text=message,
                    jurisdiction="Pakistan",
                    synthesized_answer=llm_output.structured.answer,
                    matches=saved_matches,
                    citations=saved_citations,
                )

            synth_step_id = await self._repo.create_step(
                conn,
                firm_id=firm_id,
                run_id=run_id,
                step_index=step_idx,
                step_name="synthesize_response",
                agent_name=primary_agent,
                status="completed",
                output_summary={"final_status": final_status},
            )
            if effective_action is not None:
                pa = effective_action
                await self._repo.create_approval(
                    conn,
                    firm_id=firm_id,
                    run_id=run_id,
                    step_id=synth_step_id,
                    requested_by=claims.sub,
                    action_type=pa["action_type"],
                    action_summary=pa["action_summary"],
                    proposed_payload={
                        **pa,
                        "case_id": str(resolved_case_id) if resolved_case_id else None,
                    },
                )
            await self._repo.finalize_run(
                conn,
                run_id=run_id,
                agent_name=primary_agent,
                status=final_status,
                output_payload=llm_output.structured.model_dump(mode="json"),
                input_tokens=llm_output.input_tokens,
                output_tokens=llm_output.output_tokens,
                research_session_id=linked_session_id,
            )

        async with self._db_manager.user_transaction(claims) as conn:
            hydrated = await self._repo.get_run(conn, run_id=run_id)
            assert hydrated is not None
            return hydrated

    async def list_runs(
        self,
        claims: VerifiedJwtClaims,
        *,
        case_id: UUID | None = None,
        document_id: UUID | None = None,
        limit: int = 30,
    ) -> AgentRunListResponse:
        async with self._db_manager.user_transaction(claims) as conn:
            items = await self._repo.list_runs(
                conn, case_id=case_id, document_id=document_id, limit=limit
            )
            return AgentRunListResponse(items=items, total=len(items))

    async def get_run(
        self, claims: VerifiedJwtClaims, *, run_id: UUID
    ) -> AgentRunResponse:
        async with self._db_manager.user_transaction(claims) as conn:
            run = await self._repo.get_run(conn, run_id=run_id)
            if run is None:
                raise AppException(
                    "Agent run not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="run_not_found",
                )
            return run

    async def list_approvals(
        self,
        claims: VerifiedJwtClaims,
        *,
        status_filter: str | None = None,
    ) -> AgentApprovalListResponse:
        async with self._db_manager.user_transaction(claims) as conn:
            items = await self._repo.list_approvals(conn, status=status_filter)
            return AgentApprovalListResponse(items=items, total=len(items))

    async def decide_approval(
        self,
        claims: VerifiedJwtClaims,
        *,
        approval_id: UUID,
        decision: str,
        note: str | None = None,
    ) -> AgentApprovalResponse:
        # 1. Verify user can see the approval under RLS before deciding.
        async with self._db_manager.user_transaction(claims) as conn:
            existing = await self._repo.get_approval_row(conn, approval_id=approval_id)
            if existing is None:
                raise AppException(
                    "Approval request not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="approval_not_found",
                )

        if existing["status"] != "pending":
            raise AppException(
                f"Approval request is already {existing['status']}.",
                status_code=status.HTTP_409_CONFLICT,
                code="approval_already_decided",
            )

        # 2. Persist decision (DB trigger enforce_approval_rules blocks self-approval in multi-user firms!).
        try:
            async with self._db_manager.system_transaction() as conn:
                decided = await self._repo.decide_approval(
                    conn,
                    approval_id=approval_id,
                    decided_by=claims.sub,
                    status=decision,
                    decision_note=note,
                )
        except asyncpg.InsufficientPrivilegeError as exc:
            raise AppException(
                "Self-approval is not permitted in multi-user firm workspaces.",
                status_code=status.HTTP_403_FORBIDDEN,
                code="self_approval_forbidden",
            ) from exc
        except asyncpg.PostgresError as exc:
            raise AppException(
                "Approval decision could not be recorded.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="approval_decision_failed",
            ) from exc

        # 3. If approved, execute ONLY safe internal actions strictly under user_transaction(claims).
        if decision == "approved":
            await self._execute_approved_action(claims, decided)

        async with self._db_manager.system_transaction() as conn:
            await self._repo.update_run_status_after_approval(
                conn,
                run_id=decided.run_id,
                new_status="completed" if decision == "approved" else "cancelled",
            )
            await self._repo.append_log(
                conn,
                firm_id=existing["firm_id"],
                run_id=decided.run_id,
                step_id=existing.get("step_id"),
                log_level="INFO",
                event_type=f"approval_{decision}",
                message=f"Action '{decided.action_type}' {decision} by user.",
            )
        return decided

    async def _execute_approved_action(
        self, claims: VerifiedJwtClaims, approval: AgentApprovalResponse
    ) -> None:
        payload = approval.proposed_payload
        raw_case_id = payload.get("case_id")
        case_id = UUID(raw_case_id) if raw_case_id else None
        title = str(payload.get("title") or "AI-suggested item").strip()[:200]
        description = str(payload.get("description") or "").strip() or None

        async with self._db_manager.user_transaction(claims) as conn:
            if case_id is not None:
                case = await self._cases.get_case(conn, case_id=case_id)
                if case is None:
                    raise AppException(
                        "Target case is no longer accessible.",
                        status_code=status.HTTP_403_FORBIDDEN,
                        code="forbidden",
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

            if approval.action_type == "create_task":
                due_at = None
                if payload.get("due_at_iso"):
                    try:
                        due_at = datetime.fromisoformat(
                            str(payload["due_at_iso"]).replace("Z", "+00:00")
                        )
                    except ValueError:
                        due_at = None
                priority = str(payload.get("priority") or "medium").lower()
                if priority not in ("low", "medium", "high", "urgent"):
                    priority = "medium"
                await self._schedule.create_task(
                    conn,
                    firm_id=firm_id,
                    created_by=claims.sub,
                    values={
                        "case_id": case_id,
                        "title": title,
                        "description": description,
                        "priority": priority,
                        "due_at": due_at,
                        "status": "todo",
                        "visibility": "firm",
                    },
                )
            elif approval.action_type == "create_reminder":
                remind_at = datetime.now(timezone.utc)
                if payload.get("due_at_iso"):
                    try:
                        remind_at = datetime.fromisoformat(
                            str(payload["due_at_iso"]).replace("Z", "+00:00")
                        )
                    except ValueError:
                        pass
                await self._schedule.create_reminder(
                    conn,
                    firm_id=firm_id,
                    user_id=claims.sub,
                    values={
                        "case_id": case_id,
                        "title": title,
                        "remind_at": remind_at,
                        "channel": "in_app",
                    },
                )
            elif approval.action_type == "save_case_note" and case_id is not None:
                await self._cases.create_case_event(
                    conn,
                    firm_id=firm_id,
                    case_id=case_id,
                    created_by=claims.sub,
                    event_type="note",
                    title=title,
                    description=description,
                    metadata={"source": "ai_assistant_approved"},
                )
