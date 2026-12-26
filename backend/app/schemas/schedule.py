from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

HearingStatus = Literal["scheduled", "adjourned", "completed", "cancelled"]
TaskStatus = Literal["todo", "in_progress", "blocked", "done", "cancelled"]
TaskPriority = Literal["low", "medium", "high", "urgent"]
Visibility = Literal["firm", "private"]
ReminderStatus = Literal["pending", "sent", "dismissed", "failed", "cancelled"]
ReminderChannel = Literal["in_app"]


def _strip_required(value: str, label: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{label} cannot be blank.")
    return cleaned


def _strip_optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _require_tz_aware(dt: datetime | None, field_name: str) -> datetime | None:
    if dt is not None and (dt.tzinfo is None or dt.utcoffset() is None):
        raise ValueError(f"{field_name} must include a timezone offset (ISO-8601).")
    return dt


class WorkspaceMemberResponse(BaseModel):
    user_id: UUID
    full_name: str
    email: str | None = None
    role: str


class WorkspaceMemberListResponse(BaseModel):
    items: list[WorkspaceMemberResponse]
    total: int


# ---------------------------------------------------------------------------
# Hearings
# ---------------------------------------------------------------------------


class HearingCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: UUID
    title: str = Field(..., min_length=1, max_length=200)
    hearing_type: str = Field(default="general", min_length=1, max_length=80)
    court_name: str | None = Field(default=None, max_length=200)
    courtroom: str | None = Field(default=None, max_length=100)
    judge_name: str | None = Field(default=None, max_length=160)
    assigned_lawyer_id: UUID | None = None
    scheduled_at: datetime
    end_at: datetime | None = None
    status: HearingStatus = "scheduled"
    outcome_summary: str | None = Field(default=None, max_length=2000)
    next_hearing_at: datetime | None = None

    @field_validator("title", "hearing_type")
    @classmethod
    def validate_required_strings(cls, value: str, info) -> str:
        return _strip_required(value, info.field_name)

    @field_validator("court_name", "courtroom", "judge_name", "outcome_summary")
    @classmethod
    def validate_optional_strings(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @field_validator("scheduled_at", "end_at", "next_hearing_at")
    @classmethod
    def validate_tz(cls, value: datetime | None, info) -> datetime | None:
        return _require_tz_aware(value, info.field_name)

    @model_validator(mode="after")
    def validate_end_after_start(self) -> HearingCreateRequest:
        if self.end_at is not None and self.end_at < self.scheduled_at:
            raise ValueError("end_at must be on or after scheduled_at.")
        return self


class HearingUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    hearing_type: str | None = Field(default=None, min_length=1, max_length=80)
    court_name: str | None = Field(default=None, max_length=200)
    courtroom: str | None = Field(default=None, max_length=100)
    judge_name: str | None = Field(default=None, max_length=160)
    assigned_lawyer_id: UUID | None = None
    scheduled_at: datetime | None = None
    end_at: datetime | None = None
    status: HearingStatus | None = None
    outcome_summary: str | None = Field(default=None, max_length=2000)
    next_hearing_at: datetime | None = None

    @field_validator("title", "hearing_type")
    @classmethod
    def validate_non_blank(cls, value: str | None, info) -> str | None:
        if value is None:
            return None
        return _strip_required(value, info.field_name)

    @field_validator("court_name", "courtroom", "judge_name", "outcome_summary")
    @classmethod
    def validate_optional_strings(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @field_validator("scheduled_at", "end_at", "next_hearing_at")
    @classmethod
    def validate_tz(cls, value: datetime | None, info) -> datetime | None:
        return _require_tz_aware(value, info.field_name)


class HearingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    firm_id: UUID
    case_id: UUID
    case_title: str | None = None
    case_number: str | None = None
    created_by: UUID | None = None
    assigned_lawyer_id: UUID | None = None
    assigned_lawyer_name: str | None = None
    title: str
    hearing_type: str
    court_name: str | None = None
    courtroom: str | None = None
    judge_name: str | None = None
    scheduled_at: datetime
    end_at: datetime | None = None
    status: HearingStatus
    outcome_summary: str | None = None
    next_hearing_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class HearingListResponse(BaseModel):
    items: list[HearingResponse]
    total: int
    limit: int
    offset: int


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------


class TaskCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: UUID | None = None
    hearing_id: UUID | None = None
    assigned_to: UUID | None = None
    title: str = Field(..., min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    status: TaskStatus = "todo"
    priority: TaskPriority = "medium"
    due_at: datetime | None = None
    visibility: Visibility = "firm"

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        return _strip_required(value, "title")

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @field_validator("due_at")
    @classmethod
    def validate_due_tz(cls, value: datetime | None) -> datetime | None:
        return _require_tz_aware(value, "due_at")


class TaskUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: UUID | None = None
    hearing_id: UUID | None = None
    assigned_to: UUID | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    status: TaskStatus | None = None
    priority: TaskPriority | None = None
    due_at: datetime | None = None
    visibility: Visibility | None = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "title")

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @field_validator("due_at")
    @classmethod
    def validate_due_tz(cls, value: datetime | None) -> datetime | None:
        return _require_tz_aware(value, "due_at")


class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    firm_id: UUID
    case_id: UUID | None = None
    case_title: str | None = None
    case_number: str | None = None
    hearing_id: UUID | None = None
    hearing_title: str | None = None
    created_by: UUID
    assigned_to: UUID | None = None
    assigned_to_name: str | None = None
    title: str
    description: str | None = None
    status: TaskStatus
    priority: TaskPriority
    due_at: datetime | None = None
    completed_at: datetime | None = None
    visibility: Visibility
    is_overdue: bool = False
    created_at: datetime
    updated_at: datetime


class TaskListResponse(BaseModel):
    items: list[TaskResponse]
    total: int
    limit: int
    offset: int


# ---------------------------------------------------------------------------
# Reminders (in-app records only — no push/email/background delivery in Phase 5)
# ---------------------------------------------------------------------------


class ReminderCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: UUID | None = None
    hearing_id: UUID | None = None
    task_id: UUID | None = None
    title: str = Field(..., min_length=1, max_length=200)
    remind_at: datetime
    channel: ReminderChannel = "in_app"

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        return _strip_required(value, "title")

    @field_validator("remind_at")
    @classmethod
    def validate_remind_tz(cls, value: datetime) -> datetime:
        checked = _require_tz_aware(value, "remind_at")
        assert checked is not None
        return checked

    @model_validator(mode="after")
    def require_target_link(self) -> ReminderCreateRequest:
        if self.hearing_id is None and self.task_id is None and self.case_id is None:
            raise ValueError("Reminder must be linked to a hearing, task, or case.")
        return self


class ReminderUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    remind_at: datetime | None = None
    status: Literal["pending", "dismissed", "cancelled"] | None = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "title")

    @field_validator("remind_at")
    @classmethod
    def validate_remind_tz(cls, value: datetime | None) -> datetime | None:
        return _require_tz_aware(value, "remind_at")


class ReminderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    firm_id: UUID
    user_id: UUID
    case_id: UUID | None = None
    case_title: str | None = None
    hearing_id: UUID | None = None
    hearing_title: str | None = None
    task_id: UUID | None = None
    task_title: str | None = None
    title: str
    remind_at: datetime
    channel: str
    status: ReminderStatus
    sent_at: datetime | None = None
    acknowledged_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ReminderListResponse(BaseModel):
    items: list[ReminderResponse]
    total: int


# ---------------------------------------------------------------------------
# Calendar Agenda
# ---------------------------------------------------------------------------


class CalendarAgendaResponse(BaseModel):
    date_from: datetime
    date_to: datetime
    hearings: list[HearingResponse]
    tasks: list[TaskResponse]
    pending_reminders: list[ReminderResponse]
