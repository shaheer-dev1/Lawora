from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    """Structured error payload returned by exception handlers."""

    code: str
    message: str
    request_id: str | None = None
    timestamp: datetime
    details: Any | None = None


class ErrorResponse(BaseModel):
    """Top-level error envelope."""

    error: ErrorDetail


class AppInfoResponse(BaseModel):
    """Basic application metadata returned by GET /."""

    name: str
    version: str
    environment: str
    api_v1_prefix: str
    docs_url: str | None = None
    status: str = Field(default="running")
    timestamp: datetime
