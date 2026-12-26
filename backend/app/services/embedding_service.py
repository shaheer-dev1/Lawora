from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Sequence
from typing import Any

from fastapi import status

from app.config.settings import Settings
from app.core.exceptions import AppException

logger = logging.getLogger("casediary.embeddings")

_EMBED_BATCH_SIZE = 16


def l2_normalize(values: Sequence[float]) -> list[float]:
    """L2-normalize reduced-dimension Gemini embeddings for stable cosine retrieval."""
    floats = [float(v) for v in values]
    norm = math.sqrt(sum(v * v for v in floats))
    if norm <= 0.0 or not math.isfinite(norm):
        return floats
    return [v / norm for v in floats]


def format_pgvector(values: Sequence[float]) -> str:
    """Serialize an embedding vector into PostgreSQL pgvector literal syntax `[v1,v2,...]`."""
    cleaned: list[str] = []
    for v in values:
        fv = float(v)
        if not math.isfinite(fv):
            raise ValueError("Embedding vector contains non-finite values.")
        cleaned.append(f"{fv:.7f}")
    return "[" + ",".join(cleaned) + "]"


class GeminiEmbeddingClient:
    """Gemini embedding client for Phase 7 semantic search and hybrid RAG."""

    def __init__(self, settings: Settings) -> None:
        self._provider = settings.ai_provider
        self._api_key = (
            settings.gemini_api_key.get_secret_value()
            if settings.gemini_api_key is not None
            else None
        )
        self._model = settings.gemini_embedding_model
        self._dimensions = settings.gemini_embedding_dimensions
        self._timeout_seconds = settings.gemini_timeout_seconds

    @property
    def is_configured(self) -> bool:
        return self._provider == "gemini" and bool(self._api_key)

    @property
    def model_name(self) -> str:
        return self._model

    @property
    def dimensions(self) -> int:
        return self._dimensions

    async def embed_query(self, query: str) -> list[float]:
        """Generate a normalized RETRIEVAL_QUERY embedding for natural-language legal search."""
        cleaned = query.strip()
        if not cleaned:
            raise AppException(
                "Search query cannot be blank.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="invalid_query",
            )
        vectors = await self._embed_batch([cleaned], task_type="RETRIEVAL_QUERY")
        return vectors[0]

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Generate normalized RETRIEVAL_DOCUMENT embeddings in bounded batches."""
        cleaned = [t.strip() for t in texts if t and t.strip()]
        if not cleaned:
            return []
        all_vectors: list[list[float]] = []
        for start in range(0, len(cleaned), _EMBED_BATCH_SIZE):
            batch = cleaned[start : start + _EMBED_BATCH_SIZE]
            vecs = await self._embed_batch(batch, task_type="RETRIEVAL_DOCUMENT")
            all_vectors.extend(vecs)
        return all_vectors

    async def _embed_batch(
        self, texts: list[str], *, task_type: str
    ) -> list[list[float]]:
        if not self.is_configured:
            raise AppException(
                "Gemini API is not configured on the backend. Set GEMINI_API_KEY in backend/.env.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="ai_not_configured",
            )

        last_exc: Exception | None = None
        response: Any = None
        for attempt in range(2):
            try:
                response = await asyncio.wait_for(
                    asyncio.to_thread(self._call_sync, texts, task_type),
                    timeout=self._timeout_seconds,
                )
                break
            except asyncio.TimeoutError as exc:
                raise AppException(
                    "Embedding request timed out. Please try again.",
                    status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                    code="ai_timeout",
                ) from exc
            except Exception as exc:
                last_exc = exc
                err_text = str(exc).lower()
                is_transient_503 = "503" in err_text or "unavailable" in err_text
                if is_transient_503 and attempt == 0:
                    await asyncio.sleep(1.0)
                    continue
                logger.warning(
                    "gemini_embedding_failed",
                    extra={"error_type": type(exc).__name__, "model": self._model},
                )
                if (
                    "429" in err_text
                    or "quota" in err_text
                    or "rate" in err_text
                    or "resource_exhausted" in err_text
                ):
                    raise AppException(
                        "Gemini embedding quota or rate limit exceeded. Please try again later.",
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
                        "Configured Gemini embedding model is unavailable for this API key.",
                        status_code=status.HTTP_502_BAD_GATEWAY,
                        code="ai_model_unavailable",
                    ) from exc
                raise AppException(
                    "Embedding generation failed. Please try again.",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    code="ai_provider_error",
                ) from exc

        embeddings = getattr(response, "embeddings", None) or []
        if len(embeddings) != len(texts):
            raise AppException(
                "Embedding response length mismatch.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="ai_provider_error",
            ) from last_exc

        result: list[list[float]] = []
        for item in embeddings:
            vals = getattr(item, "values", None)
            if not vals or len(vals) != self._dimensions:
                raise AppException(
                    "Unexpected embedding vector dimensionality.",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    code="ai_provider_error",
                )
            result.append(l2_normalize(vals))
        return result

    def _call_sync(self, texts: list[str], task_type: str) -> Any:
        from google import genai
        from google.genai import types

        timeout_ms = max(1000, int(self._timeout_seconds * 1000))
        client = genai.Client(
            api_key=self._api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )
        return client.models.embed_content(
            model=self._model,
            contents=texts,
            config=types.EmbedContentConfig(
                output_dimensionality=self._dimensions,
                task_type=task_type,
            ),
        )
