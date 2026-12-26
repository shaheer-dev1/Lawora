from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

DocumentCategory = Literal[
    "pleading",
    "evidence",
    "order",
    "judgment",
    "contract",
    "affidavit",
    "correspondence",
    "other",
]
DocumentProcessingStatus = Literal[
    "pending",
    "extracting",
    "ocr_processing",
    "chunking",
    "analyzing",
    "ready",
    "failed",
]
DocumentVisibility = Literal["firm", "private"]
AnalysisType = Literal[
    "summary",
    "timeline",
    "risk_assessment",
    "key_issues",
    "contradictions",
    "custom",
]
AnalysisStatus = Literal["pending", "completed", "failed"]
EntityType = Literal[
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
]


class DocumentSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    firm_id: UUID
    case_id: UUID
    uploaded_by: UUID
    storage_bucket: str
    original_filename: str
    mime_type: str
    file_size_bytes: int
    page_count: int | None = None
    document_category: DocumentCategory
    processing_status: DocumentProcessingStatus
    processing_error: str | None = None
    ocr_used: bool
    extracted_text_preview: str | None = None
    visibility: DocumentVisibility
    latest_analysis_status: AnalysisStatus | None = None
    created_at: datetime
    updated_at: datetime


class DocumentListResponse(BaseModel):
    items: list[DocumentSummaryResponse]
    total: int


class ExtractedEntityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    firm_id: UUID
    case_id: UUID
    document_id: UUID
    analysis_id: UUID | None = None
    entity_type: EntityType
    entity_value: str
    normalized_value: str | None = None
    context_snippet: str | None = None
    verified_by: UUID | None = None
    verified_at: datetime | None = None
    created_at: datetime


class DocumentAnalysisResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    firm_id: UUID
    case_id: UUID
    document_id: UUID
    created_by: UUID | None = None
    analysis_type: AnalysisType
    provider: str
    model_name: str
    prompt_version: str
    status: AnalysisStatus
    summary: str | None = None
    structured_output: dict[str, Any] = Field(default_factory=dict)
    input_tokens: int | None = None
    output_tokens: int | None = None
    error_message: str | None = None
    cached: bool = False
    created_at: datetime
    updated_at: datetime


class DocumentDetailResponse(DocumentSummaryResponse):
    chunk_count: int = 0
    latest_analysis: DocumentAnalysisResponse | None = None
    analyses: list[DocumentAnalysisResponse] = Field(default_factory=list)
    entities: list[ExtractedEntityResponse] = Field(default_factory=list)


class DocumentDownloadResponse(BaseModel):
    signed_url: str
    expires_in_seconds: int
    filename: str
    mime_type: str


class AnalyzeDocumentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    analysis_type: AnalysisType = "summary"
    force: bool = False
