from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Backend service health status response."""

    status: Literal["ok"] = "ok"
    service: str
    version: str
    environment: str
    timestamp: datetime


DatabaseStatusValue = Literal[
    "connected",
    "not_configured",
    "misconfigured",
    "unavailable",
]


class DatabaseHealthResponse(BaseModel):
    """Honest database connectivity check response."""

    status: DatabaseStatusValue
    configured: bool
    connected: bool
    provider: str = Field(default="supabase_postgresql")
    driver: str
    latency_ms: float | None = None
    message: str
    timestamp: datetime
