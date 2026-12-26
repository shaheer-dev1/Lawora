from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

LegalSourceType = Literal[
    "statute",
    "case_law",
    "regulation",
    "constitution",
    "practice_note",
    "template",
]
LegalAuthorityLevel = Literal[
    "constitutional",
    "statutory",
    "appellate",
    "tribunal",
    "secondary",
    "internal",
]


class LegalSourceResponse(BaseModel):
    id: UUID
    firm_id: UUID | None = None
    is_global: bool = False
    source_code: str
    title: str
    jurisdiction: str
    authority_level: str
    source_type: str
    base_url: str | None = None
    is_active: bool
    document_count: int = 0


class LegalSourceListResponse(BaseModel):
    items: list[LegalSourceResponse]
    total: int


class LegalChunkResponse(BaseModel):
    id: UUID
    chunk_index: int
    section_ref: str | None = None
    heading: str | None = None
    content: str
    has_embedding: bool = False


class LegalDocumentSummaryResponse(BaseModel):
    id: UUID
    source_id: UUID
    source_title: str | None = None
    source_type: str | None = None
    authority_level: str | None = None
    firm_id: UUID | None = None
    is_global: bool = False
    citation_string: str | None = None
    title: str
    court_name: str | None = None
    jurisdiction: str
    decision_date: date | None = None
    status: str
    source_url: str | None = None
    has_file: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)
    chunk_count: int = 0
    embedded_chunk_count: int = 0
    matched_snippet: str | None = None
    matched_section: str | None = None
    created_at: datetime


class LegalDocumentDetailResponse(LegalDocumentSummaryResponse):
    chunks: list[LegalChunkResponse] = Field(default_factory=list)


class LegalDocumentListResponse(BaseModel):
    items: list[LegalDocumentSummaryResponse]
    total: int


class LegalDocumentDownloadResponse(BaseModel):
    signed_url: str
    expires_in_seconds: int
    filename: str
    mime_type: str


class CreateFirmLegalDocumentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_title: str = Field(..., min_length=2, max_length=200)
    source_type: LegalSourceType = "practice_note"
    authority_level: LegalAuthorityLevel = "internal"
    jurisdiction: str = Field(default="Pakistan", min_length=2, max_length=100)
    title: str = Field(..., min_length=2, max_length=240)
    citation_string: str | None = Field(default=None, max_length=200)
    court_name: str | None = Field(default=None, max_length=200)
    decision_date: date | None = None
    source_url: str | None = Field(default=None, max_length=500)
    section_ref: str | None = Field(default=None, max_length=100)
    content: str = Field(..., min_length=10, max_length=100000)

    @field_validator("source_title", "title", "jurisdiction", "content")
    @classmethod
    def strip_required(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned


class HybridLegalMatch(BaseModel):
    legal_document_id: UUID
    legal_chunk_id: UUID
    source_id: UUID
    title: str
    citation_string: str | None = None
    source_title: str
    source_type: str
    authority_level: str
    jurisdiction: str
    court_name: str | None = None
    is_global: bool = False
    section_ref: str | None = None
    heading: str | None = None
    snippet: str
    retrieval_method: Literal["vector", "fts", "hybrid"]
    vector_score: float = 0.0
    fts_score: float = 0.0
    hybrid_score: float = 0.0


class LegalCitationItem(BaseModel):
    legal_document_id: UUID
    legal_chunk_id: UUID | None = None
    title: str
    citation_text: str
    section_ref: str | None = None
    quoted_excerpt: str
    relevance_reason: str | None = None
    verification_status: Literal["verified", "unverified", "disputed", "not_found"] = "verified"
    retrieval_method: str = "hybrid"
    relevance_score: float = 0.0


class LegalRagQueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(..., min_length=2, max_length=1500)
    case_id: UUID | None = None
    source_type: LegalSourceType | None = None
    jurisdiction: str | None = Field(default=None, max_length=100)
    limit: int = Field(default=6, ge=1, le=12)
    save_session: bool = True

    @field_validator("query")
    @classmethod
    def strip_query(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Please enter a valid legal research question.")
        return cleaned


class LegalRagResponse(BaseModel):
    session_id: UUID | None = None
    query: str
    grounded: bool
    retrieval_mode: str
    answer: str
    key_points: list[str] = Field(default_factory=list)
    relevant_sections: list[str] = Field(default_factory=list)
    citations: list[LegalCitationItem] = Field(default_factory=list)
    matches: list[HybridLegalMatch] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    model_name: str | None = None
    disclaimer: str = (
        "Grounded strictly on stored legal sources in Lawora. "
        "Verify statutory wording and reported judgments against the official Pakistan Code / Gazette."
    )


class LegalResearchSessionSummary(BaseModel):
    id: UUID
    title: str
    query_text: str
    jurisdiction: str | None = None
    status: str
    case_id: UUID | None = None
    synthesized_answer: str | None = None
    result_count: int = 0
    citation_count: int = 0
    created_at: datetime


class LegalResearchSessionDetail(LegalResearchSessionSummary):
    matches: list[HybridLegalMatch] = Field(default_factory=list)
    citations: list[LegalCitationItem] = Field(default_factory=list)


class LegalResearchSessionListResponse(BaseModel):
    items: list[LegalResearchSessionSummary]
    total: int
