from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

ReportType = Literal[
    "case_summary",
    "hearing_digest",
    "research_brief",
    "client_update",
    "firm_activity",
    "custom",
]
ReportVisibility = Literal["firm", "private"]


class GenerateReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: UUID | None = None
    report_type: ReportType = "case_summary"
    title: str | None = Field(default=None, max_length=200)
    visibility: ReportVisibility = "firm"
    custom_notes: str | None = Field(default=None, max_length=3000)
    include_ai_analysis: bool = True
    include_documents: bool = True
    include_research: bool = True

    @field_validator("title", "custom_notes")
    @classmethod
    def strip_optional(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned if cleaned else None


class ReportPreviewPage(BaseModel):
    page_number: int
    width: int
    height: int
    image_base64: str


class ReportSummaryMetrics(BaseModel):
    hearings_count: int = 0
    tasks_total: int = 0
    tasks_done: int = 0
    tasks_overdue: int = 0
    documents_count: int = 0
    analyses_count: int = 0
    events_count: int = 0
    research_sessions_count: int = 0
    citations_count: int = 0


class ReportPreviewResponse(BaseModel):
    title: str
    report_type: ReportType
    case_id: UUID | None = None
    case_title: str | None = None
    filename: str
    page_count: int
    file_size_bytes: int
    summary_metrics: ReportSummaryMetrics
    sections_included: list[str] = Field(default_factory=list)
    preview_pages: list[ReportPreviewPage] = Field(default_factory=list)


class GeneratedReportResponse(BaseModel):
    id: UUID
    firm_id: UUID
    case_id: UUID | None = None
    case_title: str | None = None
    case_number: str | None = None
    generated_by: UUID
    generated_by_name: str | None = None
    report_type: ReportType
    title: str
    storage_bucket: str
    mime_type: str
    file_size_bytes: int
    sha256_checksum: str | None = None
    visibility: ReportVisibility
    created_at: datetime


class GeneratedReportListResponse(BaseModel):
    items: list[GeneratedReportResponse]
    total: int


class ReportDownloadResponse(BaseModel):
    signed_url: str
    expires_in_seconds: int
    filename: str
    mime_type: str = "application/pdf"
    extra: dict[str, Any] = Field(default_factory=dict)
