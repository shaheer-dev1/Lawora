from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import get_current_user, get_schedule_service
from app.core.security import VerifiedJwtClaims
from app.schemas.schedule import (
    CalendarAgendaResponse,
    HearingCreateRequest,
    HearingListResponse,
    HearingResponse,
    HearingStatus,
    HearingUpdateRequest,
    ReminderCreateRequest,
    ReminderListResponse,
    ReminderResponse,
    ReminderStatus,
    ReminderUpdateRequest,
    TaskCreateRequest,
    TaskListResponse,
    TaskPriority,
    TaskResponse,
    TaskStatus,
    TaskUpdateRequest,
    WorkspaceMemberListResponse,
)
from app.services.schedule_service import ScheduleService

router = APIRouter(tags=["schedule"])


@router.get(
    "/schedule/members",
    response_model=WorkspaceMemberListResponse,
    summary="List active members in the current workspace for assignee pickers",
)
async def list_workspace_members(
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ScheduleService = Depends(get_schedule_service),
) -> WorkspaceMemberListResponse:
    items = await service.list_workspace_members(claims)
    return WorkspaceMemberListResponse(items=items, total=len(items))


@router.get(
    "/schedule/calendar",
    response_model=CalendarAgendaResponse,
    summary="Fetch hearings, due tasks, and pending reminders within a date range",
)
async def get_calendar_agenda(
    date_from: datetime = Query(...),
    date_to: datetime = Query(...),
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ScheduleService = Depends(get_schedule_service),
) -> CalendarAgendaResponse:
    return await service.get_calendar_agenda(
        claims, date_from=date_from, date_to=date_to
    )


# ---------------------------------------------------------------------------
# Hearings
# ---------------------------------------------------------------------------


@router.get("/hearings", response_model=HearingListResponse)
async def list_hearings(
    case_id: UUID | None = Query(default=None),
    status_filter: HearingStatus | None = Query(default=None, alias="status"),
    scope: Literal["all", "upcoming", "past"] = Query(default="all"),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ScheduleService = Depends(get_schedule_service),
) -> HearingListResponse:
    return await service.list_hearings(
        claims,
        case_id=case_id,
        status_filter=status_filter,
        scope=scope,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/hearings",
    response_model=HearingResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_hearing(
    payload: HearingCreateRequest,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ScheduleService = Depends(get_schedule_service),
) -> HearingResponse:
    return await service.create_hearing(claims, payload)


@router.get("/hearings/{hearing_id}", response_model=HearingResponse)
async def get_hearing(
    hearing_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ScheduleService = Depends(get_schedule_service),
) -> HearingResponse:
    return await service.get_hearing(claims, hearing_id=hearing_id)


@router.patch("/hearings/{hearing_id}", response_model=HearingResponse)
async def update_hearing(
    hearing_id: UUID,
    payload: HearingUpdateRequest,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ScheduleService = Depends(get_schedule_service),
) -> HearingResponse:
    return await service.update_hearing(
        claims, hearing_id=hearing_id, payload=payload
    )


@router.delete("/hearings/{hearing_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_hearing(
    hearing_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ScheduleService = Depends(get_schedule_service),
) -> Response:
    await service.delete_hearing(claims, hearing_id=hearing_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------


@router.get("/tasks", response_model=TaskListResponse)
async def list_tasks(
    case_id: UUID | None = Query(default=None),
    hearing_id: UUID | None = Query(default=None),
    status_filter: TaskStatus | None = Query(default=None, alias="status"),
    priority: TaskPriority | None = Query(default=None),
    due_bucket: Literal["all", "overdue", "upcoming"] = Query(default="all"),
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ScheduleService = Depends(get_schedule_service),
) -> TaskListResponse:
    return await service.list_tasks(
        claims,
        case_id=case_id,
        hearing_id=hearing_id,
        status_filter=status_filter,
        priority=priority,
        due_bucket=due_bucket,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/tasks",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_task(
    payload: TaskCreateRequest,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ScheduleService = Depends(get_schedule_service),
) -> TaskResponse:
    return await service.create_task(claims, payload)


@router.get("/tasks/{task_id}", response_model=TaskResponse)
async def get_task(
    task_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ScheduleService = Depends(get_schedule_service),
) -> TaskResponse:
    return await service.get_task(claims, task_id=task_id)


@router.patch("/tasks/{task_id}", response_model=TaskResponse)
async def update_task(
    task_id: UUID,
    payload: TaskUpdateRequest,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ScheduleService = Depends(get_schedule_service),
) -> TaskResponse:
    return await service.update_task(claims, task_id=task_id, payload=payload)


@router.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task(
    task_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ScheduleService = Depends(get_schedule_service),
) -> Response:
    await service.delete_task(claims, task_id=task_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Reminders (in-app records only; no push/email/background delivery)
# ---------------------------------------------------------------------------


@router.get("/reminders", response_model=ReminderListResponse)
async def list_reminders(
    status_filter: ReminderStatus | None = Query(default=None, alias="status"),
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ScheduleService = Depends(get_schedule_service),
) -> ReminderListResponse:
    return await service.list_reminders(claims, status_filter=status_filter)


@router.post(
    "/reminders",
    response_model=ReminderResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_reminder(
    payload: ReminderCreateRequest,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ScheduleService = Depends(get_schedule_service),
) -> ReminderResponse:
    return await service.create_reminder(claims, payload)


@router.patch("/reminders/{reminder_id}", response_model=ReminderResponse)
async def update_reminder(
    reminder_id: UUID,
    payload: ReminderUpdateRequest,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ScheduleService = Depends(get_schedule_service),
) -> ReminderResponse:
    return await service.update_reminder(
        claims, reminder_id=reminder_id, payload=payload
    )


@router.delete("/reminders/{reminder_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_reminder(
    reminder_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    service: ScheduleService = Depends(get_schedule_service),
) -> Response:
    await service.delete_reminder(claims, reminder_id=reminder_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
