from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Any

from fastapi import status

from app.config.settings import Settings
from app.core.exceptions import AppException

logger = logging.getLogger("casediary.gemini")

PROMPT_VERSION = "doc_summary_v1"
# Keep Gemini input bounded to stay economical for a university project.
_MAX_PROMPT_CHARS = 24000

_ALLOWED_ENTITY_TYPES = frozenset(
    {
        "person",
        "organization",
        "court",
        "judge",
        "statute",
        "section",
        "case_citation",
        "date",
        "deadline",
        "monetary_amount",
        "location",
        "case_number",
    }
)

_ANALYSIS_SYSTEM_INSTRUCTION = """You are a careful legal document assistant for Lawora.
Analyze ONLY the provided document text.
STRICT RULES:
1. Do NOT invent, guess, or fabricate missing dates, names, citations, clauses, or obligations.
2. Clearly separate:
   - extracted_facts: statements, dates, obligations, and references explicitly present in the text.
   - ai_interpretation: concise analytical summary, key issues, or notable risks strictly grounded in the text.
3. If something is missing or unclear, state that it is not specified in the document.
4. Respond strictly as valid JSON matching the requested schema. No markdown fences."""

_ANALYSIS_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "extracted_facts": {
            "type": "array",
            "items": {"type": "string"},
        },
        "obligations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "party": {"type": "string"},
                    "obligation": {"type": "string"},
                    "due_or_date": {"type": "string"},
                    "source_excerpt": {"type": "string"},
                },
                "required": ["obligation"],
            },
        },
        "ai_interpretation": {
            "type": "object",
            "properties": {
                "overview": {"type": "string"},
                "key_issues": {"type": "array", "items": {"type": "string"}},
                "risks_or_gaps": {"type": "array", "items": {"type": "string"}},
                "disclaimer": {"type": "string"},
            },
            "required": ["overview", "disclaimer"],
        },
        "entities": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "entity_type": {
                        "type": "string",
                        "enum": sorted(_ALLOWED_ENTITY_TYPES),
                    },
                    "entity_value": {"type": "string"},
                    "normalized_value": {"type": "string"},
                    "context_snippet": {"type": "string"},
                },
                "required": ["entity_type", "entity_value"],
            },
        },
        "truncated_note": {"type": "string"},
    },
    "required": [
        "summary",
        "extracted_facts",
        "obligations",
        "ai_interpretation",
        "entities",
    ],
}


@dataclass(frozen=True)
class GeminiAnalysisOutput:
    provider: str
    model_name: str
    prompt_version: str
    summary: str
    structured_output: dict[str, Any]
    entities: list[dict[str, Any]]
    input_tokens: int | None
    output_tokens: int | None


class GeminiDocumentAnalyzer:
    """Economical single-call Gemini structured document analyzer (backend-only)."""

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

    async def analyze_document_text(
        self,
        *,
        document_name: str,
        text: str,
    ) -> GeminiAnalysisOutput:
        if not self.is_configured:
            raise AppException(
                "Gemini API is not configured on the backend. Set GEMINI_API_KEY in backend/.env.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="ai_not_configured",
            )

        cleaned = text.strip()
        if not cleaned:
            raise AppException(
                "No extractable text is available for this document to analyze.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="no_extractable_text",
            )

        was_truncated = len(cleaned) > _MAX_PROMPT_CHARS
        excerpt = cleaned[:_MAX_PROMPT_CHARS]
        prompt = (
            f"Document name: {document_name}\n"
            f"Text truncated for length: {'yes' if was_truncated else 'no'}\n\n"
            f"DOCUMENT TEXT:\n{excerpt}\n\n"
            "Extract strictly factual details (names, organizations, dates, deadlines, "
            "case references/numbers, statutes/sections, monetary amounts, obligations) "
            "and keep AI interpretation clearly separated from extracted facts."
        )

        response = None
        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                response = await asyncio.wait_for(
                    asyncio.to_thread(self._call_gemini_sync, prompt),
                    timeout=self._timeout_seconds,
                )
                break
            except asyncio.TimeoutError as exc:
                raise AppException(
                    "Gemini analysis timed out. Please try again in a moment.",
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
                logger.warning("gemini_analysis_failed", extra={"error_type": type(exc).__name__})
                if "429" in err_text or "quota" in err_text or "rate" in err_text or "resource_exhausted" in err_text:
                    raise AppException(
                        "Gemini API quota or rate limit exceeded. Please try again later.",
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        code="ai_quota_exceeded",
                    ) from exc
                if "api key" in err_text or "401" in err_text or "403" in err_text:
                    raise AppException(
                        "Gemini API authentication failed. Check GEMINI_API_KEY configuration.",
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
                    "Gemini document analysis failed. Please try again later.",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    code="ai_provider_error",
                ) from exc

        if response is None:
            raise AppException(
                "Gemini document analysis failed.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="ai_provider_error",
            ) from last_exc

        return self._parse_response(response, was_truncated=was_truncated)

    def _call_gemini_sync(self, prompt: str) -> Any:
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
                system_instruction=_ANALYSIS_SYSTEM_INSTRUCTION,
                response_mime_type="application/json",
                response_json_schema=_ANALYSIS_JSON_SCHEMA,
                temperature=0.1,
                max_output_tokens=2048,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(
                    disable=True
                ),
            ),
        )

    def _parse_response(
        self, response: Any, *, was_truncated: bool
    ) -> GeminiAnalysisOutput:
        raw_text = (getattr(response, "text", None) or "").strip()
        if not raw_text:
            raise AppException(
                "Gemini returned an empty response.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="ai_empty_response",
            )
        try:
            parsed = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise AppException(
                "Gemini returned an unreadable structured response.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="ai_invalid_response",
            ) from exc

        if not isinstance(parsed, dict):
            raise AppException(
                "Gemini returned an unexpected response format.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="ai_invalid_response",
            )

        summary = str(parsed.get("summary") or "").strip() or "No summary generated."
        extracted_facts = [
            str(item).strip()
            for item in (parsed.get("extracted_facts") or [])
            if str(item).strip()
        ]
        obligations = [
            item
            for item in (parsed.get("obligations") or [])
            if isinstance(item, dict) and str(item.get("obligation") or "").strip()
        ]
        raw_interp = parsed.get("ai_interpretation")
        ai_interpretation = (
            dict(raw_interp)
            if isinstance(raw_interp, dict)
            else {
                "overview": "",
                "key_issues": [],
                "risks_or_gaps": [],
                "disclaimer": "AI-generated interpretation; verify against the original document.",
            }
        )
        ai_interpretation.setdefault(
            "disclaimer",
            "AI-generated interpretation; verify against the original document.",
        )

        entities: list[dict[str, Any]] = []
        for raw in parsed.get("entities") or []:
            if not isinstance(raw, dict):
                continue
            etype = str(raw.get("entity_type") or "").strip().lower()
            evalue = str(raw.get("entity_value") or "").strip()
            if etype not in _ALLOWED_ENTITY_TYPES or not evalue:
                continue
            entities.append(
                {
                    "entity_type": etype,
                    "entity_value": evalue[:300],
                    "normalized_value": (
                        str(raw["normalized_value"]).strip()[:300]
                        if raw.get("normalized_value")
                        else None
                    ),
                    "context_snippet": (
                        str(raw["context_snippet"]).strip()[:400]
                        if raw.get("context_snippet")
                        else None
                    ),
                }
            )

        structured_output: dict[str, Any] = {
            "extracted_facts": extracted_facts,
            "obligations": obligations,
            "ai_interpretation": ai_interpretation,
            "text_truncated": was_truncated,
        }
        if was_truncated:
            structured_output["truncated_note"] = (
                f"Only the first {_MAX_PROMPT_CHARS:,} characters were analyzed to stay within economical limits."
            )

        usage = getattr(response, "usage_metadata", None)
        input_tokens = getattr(usage, "prompt_token_count", None) if usage else None
        output_tokens = (
            getattr(usage, "candidates_token_count", None) if usage else None
        )

        return GeminiAnalysisOutput(
            provider="gemini",
            model_name=self._model,
            prompt_version=PROMPT_VERSION,
            summary=summary,
            structured_output=structured_output,
            entities=entities,
            input_tokens=int(input_tokens) if isinstance(input_tokens, int) else None,
            output_tokens=int(output_tokens) if isinstance(output_tokens, int) else None,
        )
