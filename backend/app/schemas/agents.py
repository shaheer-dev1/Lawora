from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

AgentName = Literal[
    "orchestrator",
    "document_intelligence",
    "legal_research",
    "deadline_monitoring",
    "case_planning_drafting",
]
AgentRunStatus = Literal[
    "queued",
    "running",
    "awaiting_approval",
    "completed",
    "failed",
    "cancelled",
]
ApprovalStatus = Literal["pending", "approved", "rejected", "expired", "cancelled"]
ProposedActionType = Literal["create_task", "create_reminder", "save_case_note"]


class AgentChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(..., min_length=2, max_length=2000)
    case_id: UUID | None = None
    document_id: UUID | None = None

    @field_validator("message")
    @classmethod
    def strip_message(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Please enter a valid request.")
        return cleaned


class ApprovalDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approved", "rejected"]
    note: str | None = Field(default=None, max_length=500)


class AgentReference(BaseModel):
    kind: Literal["case", "document", "hearing", "task", "legal_source"]
    id: str
    title: str
    subtitle: str | None = None


class AgentToolTrace(BaseModel):
    tool_name: str
    status: str
    duration_ms: int | None = None
    summary: str | None = None


class AgentApprovalResponse(BaseModel):
    id: UUID
    run_id: UUID
    action_type: str
    action_summary: str
    proposed_payload: dict[str, Any] = Field(default_factory=dict)
    status: ApprovalStatus
    decision_note: str | None = None
    decided_at: datetime | None = None
    created_at: datetime


class AgentContribution(BaseModel):
    agent_name: str
    display_name: str
    summary: str
    findings: list[str] = Field(default_factory=list)


class AgentStructuredOutput(BaseModel):
    answer: str
    key_points: list[str] = Field(default_factory=list)
    important_dates: list[str] = Field(default_factory=list)
    obligations: list[str] = Field(default_factory=list)
    extracted_entities: list[dict[str, str]] = Field(default_factory=list)
    missing_info_or_warnings: list[str] = Field(default_factory=list)
    delegated_agents: list[str] = Field(default_factory=list)
    agent_contributions: list[AgentContribution] = Field(default_factory=list)
    draft_title: str | None = None
    draft_content: str | None = None
    is_ai_draft: bool = False
    disclaimer: str = (
        "AI-generated assistance for review only. Verify all facts, deadlines, "
        "and legal references before relying on them."
    )
    references: list[AgentReference] = Field(default_factory=list)


class AgentRunResponse(BaseModel):
    id: UUID
    firm_id: UUID
    case_id: UUID | None = None
    workflow_name: str
    agent_name: str
    status: AgentRunStatus
    user_message: str
    structured_output: AgentStructuredOutput
    tool_calls: list[AgentToolTrace] = Field(default_factory=list)
    approvals: list[AgentApprovalResponse] = Field(default_factory=list)
    provider: str | None = None
    model_name: str | None = None
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class AgentRunListResponse(BaseModel):
    items: list[AgentRunResponse]
    total: int


class AgentApprovalListResponse(BaseModel):
    items: list[AgentApprovalResponse]
    total: int
