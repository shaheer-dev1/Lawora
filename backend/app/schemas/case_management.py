from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ClientType = Literal["individual", "organization"]
CaseStatus = Literal["open", "pending", "stayed", "closed", "archived"]
CasePriority = Literal["low", "medium", "high", "urgent"]
Visibility = Literal["firm", "private"]
PartyRole = Literal[
    "client",
    "plaintiff",
    "defendant",
    "petitioner",
    "respondent",
    "witness",
    "opposing_counsel",
    "co_counsel",
    "expert",
    "other",
]
CaseEventType = Literal[
    "filing",
    "hearing",
    "order",
    "status_change",
    "note",
    "document",
    "client_communication",
    "deadline",
    "ai_summary",
    "other",
]


def _strip_optional(value: str | None) -> str | None:
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned if cleaned else None
    return value


def _strip_required(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Field must not be blank.")
    return cleaned


# -----------------------------------------------------------------------------
# Clients
# -----------------------------------------------------------------------------


class ClientCreateRequest(BaseModel):
    """Create a client inside the active workspace."""

    model_config = ConfigDict(extra="forbid")

    firm_id: UUID | None = None
    client_type: ClientType = "individual"
    full_name: str = Field(min_length=1, max_length=200)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=500)
    identification_ref: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, v: str) -> str:
        return _strip_required(v)

    @field_validator("email", "phone", "address", "identification_ref", "notes")
    @classmethod
    def clean_optionals(cls, v: str | None) -> str | None:
        return _strip_optional(v)


class ClientUpdateRequest(BaseModel):
    """Update mutable client fields."""

    model_config = ConfigDict(extra="forbid")

    client_type: ClientType | None = None
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=500)
    identification_ref: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)
    is_archived: bool | None = None

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _strip_required(v)

    @field_validator("email", "phone", "address", "identification_ref", "notes")
    @classmethod
    def clean_optionals(cls, v: str | None) -> str | None:
        return _strip_optional(v)


class ClientResponse(BaseModel):
    id: UUID
    firm_id: UUID
    owner_user_id: UUID
    client_type: ClientType
    full_name: str
    email: str | None = None
    phone: str | None = None
    address: str | None = None
    identification_ref: str | None = None
    notes: str | None = None
    is_archived: bool
    created_at: datetime
    updated_at: datetime


class ClientListResponse(BaseModel):
    items: list[ClientResponse]
    total: int
    limit: int
    offset: int


# -----------------------------------------------------------------------------
# Case Parties & Case Events
# -----------------------------------------------------------------------------


class CasePartyCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: UUID | None = None
    party_role: PartyRole
    full_name: str = Field(min_length=1, max_length=200)
    organization_name: str | None = Field(default=None, max_length=200)
    contact_email: str | None = Field(default=None, max_length=254)
    contact_phone: str | None = Field(default=None, max_length=50)
    advocate_name: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, v: str) -> str:
        return _strip_required(v)

    @field_validator(
        "organization_name", "contact_email", "contact_phone", "advocate_name", "notes"
    )
    @classmethod
    def clean_optionals(cls, v: str | None) -> str | None:
        return _strip_optional(v)


class CasePartyResponse(BaseModel):
    id: UUID
    firm_id: UUID
    case_id: UUID
    client_id: UUID | None = None
    party_role: PartyRole
    full_name: str
    organization_name: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    advocate_name: str | None = None
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class CaseEventCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_type: CaseEventType = "note"
    title: str = Field(min_length=1, max_length=240)
    description: str | None = Field(default=None, max_length=4000)
    event_at: datetime | None = None
    visibility: Visibility = "firm"
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("title")
    @classmethod
    def clean_title(cls, v: str) -> str:
        return _strip_required(v)

    @field_validator("description")
    @classmethod
    def clean_desc(cls, v: str | None) -> str | None:
        return _strip_optional(v)


class CaseEventResponse(BaseModel):
    id: UUID
    firm_id: UUID
    case_id: UUID
    created_by: UUID | None = None
    event_type: CaseEventType
    title: str
    description: str | None = None
    event_at: datetime
    visibility: Visibility
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


# -----------------------------------------------------------------------------
# Cases
# -----------------------------------------------------------------------------


class InlineClientCreate(BaseModel):
    """Inline client details accepted when creating a case."""

    model_config = ConfigDict(extra="forbid")

    client_type: ClientType = "individual"
    full_name: str = Field(min_length=1, max_length=200)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=500)
    identification_ref: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, v: str) -> str:
        return _strip_required(v)

    @field_validator("email", "phone", "address", "identification_ref", "notes")
    @classmethod
    def clean_optionals(cls, v: str | None) -> str | None:
        return _strip_optional(v)


class CaseCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    firm_id: UUID | None = None
    primary_client_id: UUID | None = None
    new_client: InlineClientCreate | None = None
    assigned_lawyer_id: UUID | None = None
    case_number: str | None = Field(default=None, max_length=120)
    title: str = Field(min_length=1, max_length=240)
    description: str | None = Field(default=None, max_length=5000)
    case_type: str = Field(default="general", min_length=1, max_length=80)
    court_name: str | None = Field(default=None, max_length=200)
    court_location: str | None = Field(default=None, max_length=200)
    jurisdiction: str | None = Field(default=None, max_length=120)
    judge_name: str | None = Field(default=None, max_length=160)
    status: CaseStatus = "open"
    priority: CasePriority = "medium"
    visibility: Visibility = "firm"
    filing_date: date | None = None
    next_hearing_at: datetime | None = None

    @field_validator("title", "case_type")
    @classmethod
    def clean_required(cls, v: str) -> str:
        return _strip_required(v)

    @field_validator(
        "case_number",
        "description",
        "court_name",
        "court_location",
        "jurisdiction",
        "judge_name",
    )
    @classmethod
    def clean_optionals(cls, v: str | None) -> str | None:
        return _strip_optional(v)

    @model_validator(mode="after")
    def validate_client_choice(self) -> CaseCreateRequest:
        if self.primary_client_id is not None and self.new_client is not None:
            raise ValueError("Provide either primary_client_id or new_client, not both.")
        return self


class CaseUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    primary_client_id: UUID | None = None
    assigned_lawyer_id: UUID | None = None
    case_number: str | None = Field(default=None, max_length=120)
    title: str | None = Field(default=None, min_length=1, max_length=240)
    description: str | None = Field(default=None, max_length=5000)
    case_type: str | None = Field(default=None, min_length=1, max_length=80)
    court_name: str | None = Field(default=None, max_length=200)
    court_location: str | None = Field(default=None, max_length=200)
    jurisdiction: str | None = Field(default=None, max_length=120)
    judge_name: str | None = Field(default=None, max_length=160)
    status: CaseStatus | None = None
    priority: CasePriority | None = None
    visibility: Visibility | None = None
    filing_date: date | None = None
    next_hearing_at: datetime | None = None
    closed_at: datetime | None = None

    @field_validator("title", "case_type")
    @classmethod
    def clean_required_optional(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _strip_required(v)

    @field_validator(
        "case_number",
        "description",
        "court_name",
        "court_location",
        "jurisdiction",
        "judge_name",
    )
    @classmethod
    def clean_optionals(cls, v: str | None) -> str | None:
        return _strip_optional(v)


class CaseSummaryResponse(BaseModel):
    id: UUID
    firm_id: UUID
    owner_user_id: UUID
    assigned_lawyer_id: UUID | None = None
    primary_client_id: UUID | None = None
    primary_client_name: str | None = None
    case_number: str | None = None
    title: str
    description: str | None = None
    case_type: str
    court_name: str | None = None
    court_location: str | None = None
    jurisdiction: str | None = None
    judge_name: str | None = None
    status: CaseStatus
    priority: CasePriority
    visibility: Visibility
    filing_date: date | None = None
    next_hearing_at: datetime | None = None
    closed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class CaseDetailResponse(CaseSummaryResponse):
    primary_client: ClientResponse | None = None
    parties: list[CasePartyResponse] = Field(default_factory=list)
    events: list[CaseEventResponse] = Field(default_factory=list)


class CaseListResponse(BaseModel):
    items: list[CaseSummaryResponse]
    total: int
    limit: int
    offset: int
