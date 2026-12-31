from __future__ import annotations

import threading
from typing import Any

_lock = threading.Lock()
_clients: dict[tuple[str, int], Any] = {}


def get_shared_gemini_client(*, api_key: str, timeout_seconds: float) -> Any:
    """Return a cached thread-safe google-genai Client for connection reuse.

    Reusing one persistent client across requests avoids recreating TLS/HTTP
    connection pools and re-importing SDK internals on every AI call
    (observed ~4x lower latency on live Gemini benchmarks).
    """
    timeout_ms = max(1000, int(timeout_seconds * 1000))
    cache_key = (api_key, timeout_ms)
    client = _clients.get(cache_key)
    if client is not None:
        return client
    with _lock:
        client = _clients.get(cache_key)
        if client is None:
            from google import genai
            from google.genai import types

            client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(timeout=timeout_ms),
            )
            _clients[cache_key] = client
        return client
