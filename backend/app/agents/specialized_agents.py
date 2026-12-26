from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from fastapi import status

from app.agents.tool_registry import ToolExecutionResult
from app.config.settings import Settings
from app.core.exceptions import AppException
from app.schemas.agents import (
    AgentName,
    AgentReference,
    AgentStructuredOutput,
)

logger = logging.getLogger("casediary.agents")

_MAX_CONTEXT_CHARS = 18000

_AGENT_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "key_points": {"type": "array", "items": {"type": "string"}},
        "important_dates": {"type": "array", "items": {"type": "string"}},
        "obligations": {"type": "array", "items": {"type": "string"}},
        "extracted_entities": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "entity_type": {"type": "string"},
                    "entity_value": {"type": "string"},
                },
                "required": ["entity_type", "entity_value"],
            },
        },
        "missing_info_or_warnings": {"type": "array", "items": {"type": "string"}},
        "draft_title": {"type": "string"},
        "draft_content": {"type": "string"},
        "is_ai_draft": {"type": "boolean"},
        "proposed_action": {
            "type": "object",
            "properties": {
                "action_type": {
                    "type": "string",
                    "enum": ["create_task", "create_reminder", "save_case_note"],
                },
                "action_summary": {"type": "string"},
                "title": {"type": "string"},
                "description": {"type": "string"},
                "priority": {
                    "type": "string",
                    "enum": ["low", "medium", "high", "urgent"],
                },
                "due_at_iso": {"type": "string"},
            },
            "required": ["action_type", "action_summary", "title"],
        },
    },
    "required": ["answer", "key_points", "missing_info_or_warnings", "is_ai_draft"],
}

# Dedicated schema for case_planning_drafting so Gemini's structured decoder
# ALWAYS emits both `draft_title` and `draft_content` when drafting.
_DRAFTING_RESPONSE_SCHEMA = {
    **_AGENT_RESPONSE_SCHEMA,
    "required": [
        "answer",
        "key_points",
        "missing_info_or_warnings",
        "draft_title",
        "draft_content",
        "is_ai_draft",
    ],
}

_ORCHESTRATOR_SYNTHESIS_SCHEMA = {
    **_AGENT_RESPONSE_SCHEMA,
    "properties": {
        **_AGENT_RESPONSE_SCHEMA["properties"],
        "agent_contributions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "agent_name": {
                        "type": "string",
                        "enum": [
                            "document_intelligence",
                            "legal_research",
                            "deadline_monitoring",
                            "case_planning_drafting",
                        ],
                    },
                    "summary": {"type": "string"},
                    "findings": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["agent_name", "summary", "findings"],
            },
        },
    },
    "required": [
        "answer",
        "key_points",
        "missing_info_or_warnings",
        "agent_contributions",
        "is_ai_draft",
    ],
}

AGENT_SYSTEM_PROMPTS: dict[str, str] = {
    "orchestrator": """You are the Central Orchestrator inside Lawora coordinating multiple specialized legal agents.
You are given authorized tool outputs grouped under `agent_contexts` for each delegated specialized agent (e.g., `document_intelligence`, `legal_research`, `deadline_monitoring`, `case_planning_drafting`).
STRICT RULES:
1. Language matching: Respond clearly in English if asked in English, or clear Roman Urdu (preserving exact case titles, statute names, dates, amounts, and legal terms) if asked in Roman Urdu (e.g., "Mere case ki details check karo, uploaded documents analyze karo aur next hearing se pehle mujhe kya prepare karna chahiye batao.").
2. Combine ALL delegated agents' findings into ONE cohesive, actionable answer (`answer`), highlighting the top combined takeaways in `key_points`, exact dates/hearings/deadlines in `important_dates`, and action obligations in `obligations`.
3. Populate `agent_contributions` with one concise entry for EACH agent listed in `delegated_agents`, strictly reflecting ONLY the evidence retrieved by that agent.
4. NEVER invent facts, dates, documents, hearings, tasks, statutes, or legal citations not present in `agent_contexts`. If any delegated agent found no records, state that honestly.
5. Remind honestly if reminders are mentioned that reminders are personal in-app records only (no WhatsApp/email/push/background monitoring).
6. If the user asks for a draft, set `is_ai_draft=true` and populate `draft_title` and `draft_content` with `[TO BE VERIFIED: ...]` placeholders for missing facts.
7. Include `proposed_action` ONLY if the user asks to create/save/propose a follow-up task, reminder, or case note — it always requires explicit human approval.
8. Respond strictly in JSON matching the requested schema.""",
    "document_intelligence": """You are the Document Intelligence Agent inside Lawora (similar to a legal document review assistant like Kira/Litera).
Your job is to help lawyers understand uploaded legal PDFs accurately using ONLY the provided authorized document text, page markers, saved Phase 4 analysis, extracted entities, and search snippets.
STRICT RULES:
1. Language matching: Respond clearly in English if the user asks in English, or clear Roman Urdu (with exact English legal terms/case numbers/dates preserved) if the user asks in Roman Urdu (e.g., "Is judgment mein kya important points hain?").
2. Never invent dates, names, amounts, case numbers, statutes, clauses, or holdings that are not present in the document text.
3. Always provide:
   - `answer`: clear, well-structured summary directly answering the lawyer's question (cite page numbers like "Page 1" when available).
   - `key_points`: concise bullet points of the most important facts, holdings, clauses, or findings.
   - `important_dates`: exact dates and deadlines found in the document (e.g., "12 December 2026 — Order date").
   - `obligations`: explicit duties, directives, or payment/filing requirements stated in the document.
   - `extracted_entities`: key legal entities (person, organization, court, judge, case_number, statute, section, case_citation, monetary_amount, location) strictly from the text.
   - `missing_info_or_warnings`: anything unclear, missing, redacted, scanned/unreadable, or truncated.
4. Clearly distinguish extracted facts from any interpretation.
5. Respond strictly in JSON matching the requested schema.""",
    "legal_research": """You are the Legal Research Agent inside Lawora powered by Phase 7 Semantic + Full-Text Hybrid RAG.
Your job is to retrieve and explain relevant Pakistani legal provisions, rules, and verified judgments strictly from the provided authorized legal corpus (`search_legal_references`) and optional case/document snippets.
STRICT RULES:
1. Language matching: Respond clearly in English if asked in English, or clear Roman Urdu (keeping exact statute titles, section/article numbers, and PLD/SCMR citations in English) if asked in Roman Urdu (e.g., "Pakistan mein contract breach ke related relevant legal provisions kya hain?" or "Agar kisi ka cheque bounce ho jaye to kya qanooni karwai hogi?").
2. NEVER invent, guess, or fabricate ANY statute, section number, article, rule, or Supreme Court/High Court citation not explicitly present in the provided JSON context.
3. If `legal_references` in the JSON context is empty or none of the returned excerpts actually address the user's question, state clearly that the stored legal database does not currently contain a matching authentic source — do NOT cite unverified laws from training memory.
4. Explicitly state exact source document titles, citations (e.g. `PLD 2018 SC 595`, `Contract Act, 1872`), and `section_ref` values from the matched excerpts in `answer` and `key_points`, and note in `missing_info_or_warnings` to verify exact legislative wording against the official Pakistan Code / Gazette.
5. Respond strictly in JSON matching the requested schema.""",
    "deadline_monitoring": """You are the Deadline & Monitoring Agent inside Lawora.
Use ONLY the provided authorized hearings, overdue tasks, pending tasks, personal in-app reminders, current_datetime_utc, requested_window, and detected_scheduling_conflicts.
STRICT RULES:
1. Language matching: Respond clearly in English if asked in English, or clear Roman Urdu (keeping exact case titles, dates, times, courtrooms, and statuses clear) if asked in Roman Urdu (e.g., "Meri next week ki upcoming hearings konsi hain?").
2. NEVER invent hearings, dates, tasks, deadlines, or reminders not present in the context.
3. Clearly list:
   - `answer`: concise summary directly answering the query with exact dates/times, courtroom, and case titles.
   - `key_points`: upcoming hearings, overdue tasks, pending tasks, and any detected scheduling conflicts.
   - `important_dates`: exact hearing/deadline dates formatted cleanly (e.g., "2026-12-23 10:00 UTC — Arguments (Khan v. State)").
   - `obligations`: overdue or urgent pending tasks requiring action.
   - `missing_info_or_warnings`: ALWAYS mention honestly that reminders are personal in-app records only (automatic WhatsApp, email, push notifications, and background monitoring are NOT enabled). Also note if no items exist in the requested date window.
4. Only include `proposed_action` if the user explicitly asked to create a task or reminder.
5. Respond strictly in JSON matching the requested schema.""",
    "case_planning_drafting": """You are the Case Planning & Drafting Agent inside Lawora.
Use ONLY the provided authorized case details, parties, events, saved document analyses/text, hearings, and tasks.
STRICT RULES:
1. Language matching: Match the user's language for `answer` and `key_points` (clear English if asked in English; clear Roman Urdu with exact English legal terms/case numbers/dates if asked in Roman Urdu, e.g. "Mere case ke liye next steps suggest karo aur ek legal draft prepare karo."). Keep formal legal drafts clean and professional (English unless Urdu explicitly requested).
2. Whenever preparing a plan or draft, ALWAYS set `is_ai_draft=true` and populate BOTH `draft_title` AND `draft_content` with a complete, usable draft grounded strictly in the provided facts. For any missing factual detail (e.g., CNIC, address, annexure date), insert an explicit placeholder like `[TO BE VERIFIED: respondent address]` — NEVER invent facts, evidence, dates, or legal citations.
3. Put actionable next-step planning suggestions in `key_points`, key deadlines in `important_dates`, and ALL missing details / assumptions / verification requirements in `missing_info_or_warnings`.
4. Never claim a filing, notice, or action was sent or executed automatically.
5. Include a `proposed_action` (`create_task`, `create_reminder`, or `save_case_note`) ONLY when the user asks to create/save/remind/propose a follow-up action — it will NOT execute until the lawyer explicitly approves it.
6. Respond strictly in JSON matching the requested schema.""",
}

AGENT_DISPLAY_LABELS: dict[str, str] = {
    "orchestrator": "Central Orchestrator",
    "document_intelligence": "Document Intelligence Agent",
    "legal_research": "Legal Research Agent",
    "deadline_monitoring": "Deadline & Monitoring Agent",
    "case_planning_drafting": "Case Planning & Drafting Agent",
}


@dataclass(frozen=True)
class AgentLlmOutput:
    structured: AgentStructuredOutput
    proposed_action: dict[str, Any] | None
    input_tokens: int
    output_tokens: int
    model_name: str


def detect_scheduling_conflicts(hearings: list[dict[str, Any]]) -> list[str]:
    """Deterministically detect overlapping or tightly spaced (<90 min) upcoming hearings."""
    parsed: list[tuple[datetime, datetime, str]] = []
    for h in hearings:
        raw_start = h.get("scheduled_at")
        if not raw_start:
            continue
        try:
            start = datetime.fromisoformat(str(raw_start).replace("Z", "+00:00"))
        except ValueError:
            continue
        raw_end = h.get("end_at")
        try:
            end = (
                datetime.fromisoformat(str(raw_end).replace("Z", "+00:00"))
                if raw_end
                else start
            )
        except ValueError:
            end = start
        title = str(h.get("title") or "Hearing")
        parsed.append((start, end, title))

    parsed.sort(key=lambda item: item[0])
    conflicts: list[str] = []
    for i in range(len(parsed) - 1):
        s1, e1, t1 = parsed[i]
        s2, _e2, t2 = parsed[i + 1]
        gap_seconds = (s2 - max(s1, e1)).total_seconds()
        if gap_seconds <= 0:
            conflicts.append(
                f"Overlapping hearings: '{t1}' and '{t2}' on {s1.date().isoformat()}."
            )
        elif gap_seconds < 90 * 60:
            mins = int(gap_seconds // 60)
            conflicts.append(
                f"Tight schedule ({mins} min gap): '{t1}' followed by '{t2}' on {s1.date().isoformat()}."
            )
    return conflicts


def build_references_from_tools(
    results: list[ToolExecutionResult],
) -> list[AgentReference]:
    """Construct verified source references strictly from actual retrieved DB records."""
    refs: list[AgentReference] = []
    seen: set[tuple[str, str]] = set()

    def _add(kind: Any, rid: str, title: str, subtitle: str | None = None) -> None:
        key = (str(kind), rid)
        if not rid or key in seen:
            return
        seen.add(key)
        refs.append(AgentReference(kind=kind, id=rid, title=title[:140], subtitle=subtitle))

    for res in results:
        if res.status != "succeeded":
            continue
        data = res.data
        if "case" in data and isinstance(data["case"], dict):
            c = data["case"]
            _add("case", str(c.get("id") or ""), str(c.get("title") or "Case"), c.get("case_number"))
        for doc in data.get("documents") or []:
            _add("document", str(doc.get("id") or ""), str(doc.get("filename") or "Document"), doc.get("category"))
        if "document" in data and isinstance(data["document"], dict):
            d = data["document"]
            _add("document", str(d.get("id") or ""), str(d.get("filename") or "Document"))
        for m in data.get("matches") or []:
            _add(
                "document",
                str(m.get("document_id") or ""),
                str(m.get("filename") or "Document"),
                f"Page {m.get('page_start')}" if m.get("page_start") else None,
            )
        for h in data.get("hearings") or []:
            _add(
                "hearing",
                str(h.get("id") or ""),
                str(h.get("title") or "Hearing"),
                str(h.get("scheduled_at") or "")[:10] or None,
            )
        for t in (
            (data.get("tasks") or [])
            + (data.get("overdue_tasks") or [])
            + (data.get("pending_tasks") or [])
        ):
            _add(
                "task",
                str(t.get("id") or ""),
                str(t.get("title") or "Task"),
                "Overdue" if t.get("is_overdue") else str(t.get("status") or ""),
            )
        for lr in data.get("legal_references") or []:
            subtitle_parts = [
                p
                for p in (
                    lr.get("section_ref"),
                    lr.get("citation") or lr.get("source_title"),
                )
                if p
            ]
            _add(
                "legal_source",
                str(lr.get("legal_document_id") or ""),
                str(lr.get("title") or "Legal Reference"),
                " • ".join(subtitle_parts) if subtitle_parts else None,
            )
    return refs[:20]


class GeminiAgentClient:
    """Shared Gemini caller for all four specialized agents (reuses Phase 4 config)."""

    def __init__(self, settings: Settings) -> None:
        self._provider = settings.ai_provider
        self._api_key = (
            settings.gemini_api_key.get_secret_value()
            if settings.gemini_api_key is not None
            else None
        )
        self._model = settings.gemini_model
        self._timeout_seconds = settings.gemini_timeout_seconds

    @property
    def is_configured(self) -> bool:
        return self._provider == "gemini" and bool(self._api_key)

    @property
    def model_name(self) -> str:
        return self._model

    async def generate_agent_response(
        self,
        *,
        agent_name: AgentName,
        user_message: str,
        tool_context: dict[str, Any],
        references: list[AgentReference],
    ) -> AgentLlmOutput:
        if not self.is_configured:
            raise AppException(
                "Gemini API is not configured on the backend. Add GEMINI_API_KEY in backend/.env to use the AI Assistant.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="ai_not_configured",
            )

        serialized_context = json.dumps(tool_context, default=str)
        truncated = len(serialized_context) > _MAX_CONTEXT_CHARS
        if truncated:
            serialized_context = serialized_context[:_MAX_CONTEXT_CHARS] + "...[truncated]"

        prompt = (
            f"USER REQUEST:\n{user_message}\n\n"
            f"AUTHORIZED WORKSPACE CONTEXT (JSON):\n{serialized_context}\n\n"
            "Answer concisely and honestly using ONLY the authorized context above. "
            "Never fabricate facts, dates, citations, or legal authorities."
        )
        system_instruction = AGENT_SYSTEM_PROMPTS[agent_name]

        schema = (
            _ORCHESTRATOR_SYNTHESIS_SCHEMA
            if agent_name == "orchestrator"
            else _DRAFTING_RESPONSE_SCHEMA
            if agent_name == "case_planning_drafting"
            else _AGENT_RESPONSE_SCHEMA
        )
        response = None
        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                response = await asyncio.wait_for(
                    asyncio.to_thread(self._call_sync, system_instruction, prompt, schema),
                    timeout=self._timeout_seconds,
                )
                break
            except asyncio.TimeoutError as exc:
                raise AppException(
                    "AI Assistant request timed out. Please try again.",
                    status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                    code="ai_timeout",
                ) from exc
            except AppException:
                raise
            except Exception as exc:
                last_exc = exc
                err_text = str(exc).lower()
                is_transient_503 = "503" in err_text or "unavailable" in err_text
                if is_transient_503 and attempt == 0:
                    await asyncio.sleep(1.5)
                    continue
                logger.warning(
                    "agent_gemini_failed",
                    extra={"agent": agent_name, "error_type": type(exc).__name__},
                )
                if "429" in err_text or "quota" in err_text or "rate" in err_text or "resource_exhausted" in err_text:
                    raise AppException(
                        "Gemini API quota or rate limit exceeded. Please try again later.",
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        code="ai_quota_exceeded",
                    ) from exc
                if "api key" in err_text or "401" in err_text or "403" in err_text:
                    raise AppException(
                        "Gemini API authentication failed. Verify GEMINI_API_KEY configuration.",
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        code="ai_auth_failed",
                    ) from exc
                if "404" in err_text or "not_found" in err_text:
                    raise AppException(
                        "Configured Gemini model is unavailable for this API key.",
                        status_code=status.HTTP_502_BAD_GATEWAY,
                        code="ai_model_unavailable",
                    ) from exc
                if is_transient_503:
                    raise AppException(
                        "Gemini service is temporarily busy. Please try again in a moment.",
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        code="ai_provider_unavailable",
                    ) from exc
                raise AppException(
                    "AI Assistant could not complete the request. Please try again.",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    code="ai_provider_error",
                ) from exc

        if response is None:
            raise AppException(
                "AI Assistant could not complete the request.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="ai_provider_error",
            ) from last_exc

        return self._parse_output(response, references=references, truncated=truncated)

    def _call_sync(
        self, system_instruction: str, prompt: str, schema: dict[str, Any] = _AGENT_RESPONSE_SCHEMA
    ) -> Any:
        from google import genai
        from google.genai import types

        timeout_ms = max(1000, int(self._timeout_seconds * 1000))
        client = genai.Client(
            api_key=self._api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )
        return client.models.generate_content(
            model=self._model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                response_mime_type="application/json",
                response_json_schema=schema,
                temperature=0.15,
                max_output_tokens=2048,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(
                    disable=True
                ),
            ),
        )

    def _parse_output(
        self,
        response: Any,
        *,
        references: list[AgentReference],
        truncated: bool,
    ) -> AgentLlmOutput:
        raw_text = (getattr(response, "text", None) or "").strip()
        if not raw_text:
            raise AppException(
                "AI model returned an empty response.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="ai_empty_response",
            )
        try:
            parsed = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise AppException(
                "AI model returned an unreadable response format.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="ai_invalid_response",
            ) from exc

        if not isinstance(parsed, dict):
            raise AppException(
                "AI model returned an unexpected response structure.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="ai_invalid_response",
            )

        warnings = [
            str(w).strip()
            for w in (parsed.get("missing_info_or_warnings") or [])
            if str(w).strip()
        ]
        if truncated:
            warnings.append("Workspace context was shortened to fit model input limits.")

        draft_content = str(parsed.get("draft_content") or "").strip() or None
        is_ai_draft = bool(parsed.get("is_ai_draft")) or draft_content is not None
        disclaimer = (
            "AI-generated draft requiring professional review before any use or filing."
            if is_ai_draft
            else "AI-generated assistance for review only. Verify all facts, deadlines, and legal references."
        )

        extracted_entities: list[dict[str, str]] = []
        for raw_ent in parsed.get("extracted_entities") or []:
            if isinstance(raw_ent, dict):
                et = str(raw_ent.get("entity_type") or "").strip()
                ev = str(raw_ent.get("entity_value") or "").strip()
                if et and ev:
                    extracted_entities.append({"entity_type": et[:60], "entity_value": ev[:200]})

        from app.schemas.agents import AgentContribution

        contributions: list[AgentContribution] = []
        for raw_c in parsed.get("agent_contributions") or []:
            if not isinstance(raw_c, dict):
                continue
            cname = str(raw_c.get("agent_name") or "").strip()
            csum = str(raw_c.get("summary") or "").strip()
            if cname in AGENT_DISPLAY_LABELS and csum:
                contributions.append(
                    AgentContribution(
                        agent_name=cname,
                        display_name=AGENT_DISPLAY_LABELS[cname],
                        summary=csum,
                        findings=[
                            str(f).strip()
                            for f in (raw_c.get("findings") or [])
                            if str(f).strip()
                        ][:6],
                    )
                )

        structured = AgentStructuredOutput(
            answer=str(parsed.get("answer") or "").strip() or "No answer produced.",
            key_points=[
                str(p).strip()
                for p in (parsed.get("key_points") or [])
                if str(p).strip()
            ],
            important_dates=[
                str(d).strip()
                for d in (parsed.get("important_dates") or [])
                if str(d).strip()
            ],
            obligations=[
                str(o).strip()
                for o in (parsed.get("obligations") or [])
                if str(o).strip()
            ],
            extracted_entities=extracted_entities[:40],
            missing_info_or_warnings=warnings,
            agent_contributions=contributions,
            draft_title=str(parsed.get("draft_title") or "").strip() or None,
            draft_content=draft_content,
            is_ai_draft=is_ai_draft,
            disclaimer=disclaimer,
            references=references,
        )

        raw_action = parsed.get("proposed_action")
        proposed_action: dict[str, Any] | None = None
        if isinstance(raw_action, dict):
            atype = str(raw_action.get("action_type") or "").strip()
            title = str(raw_action.get("title") or "").strip()
            summary = str(raw_action.get("action_summary") or "").strip()
            if atype in ("create_task", "create_reminder", "save_case_note") and title and summary:
                proposed_action = {
                    "action_type": atype,
                    "action_summary": summary[:300],
                    "title": title[:200],
                    "description": str(raw_action.get("description") or "").strip()[:1500] or None,
                    "priority": str(raw_action.get("priority") or "medium").lower(),
                    "due_at_iso": str(raw_action.get("due_at_iso") or "").strip() or None,
                }

        usage = getattr(response, "usage_metadata", None)
        in_tok = getattr(usage, "prompt_token_count", None) if usage else None
        out_tok = getattr(usage, "candidates_token_count", None) if usage else None
        return AgentLlmOutput(
            structured=structured,
            proposed_action=proposed_action,
            input_tokens=int(in_tok) if isinstance(in_tok, int) else 0,
            output_tokens=int(out_tok) if isinstance(out_tok, int) else 0,
            model_name=self._model,
        )
