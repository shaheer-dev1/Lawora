from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import asyncpg
from fastapi import status

from app.core.exceptions import AppException
from app.core.security import VerifiedJwtClaims
from app.database.connection import DatabaseManager
from app.repositories.case_repository import CaseRepository
from app.repositories.schedule_repository import ScheduleRepository
from app.schemas.schedule import (
    CalendarAgendaResponse,
    HearingCreateRequest,
    HearingListResponse,
    HearingResponse,
    HearingUpdateRequest,
    ReminderCreateRequest,
    ReminderListResponse,
    ReminderResponse,
    ReminderUpdateRequest,
    TaskCreateRequest,
    TaskListResponse,
    TaskResponse,
    TaskUpdateRequest,
    WorkspaceMemberResponse,
)


def _translate_pg_error(exc: asyncpg.PostgresError) -> AppException:
    if isinstance(exc, asyncpg.InsufficientPrivilegeError):
        return AppException(
            "You do not have permission to perform this action.",
            status_code=status.HTTP_403_FORBIDDEN,
            code="forbidden",
        )
    if isinstance(exc, asyncpg.ForeignKeyViolationError):
        return AppException(
            "Referenced case, hearing, task, or workspace member was not found.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="invalid_reference",
        )
    if isinstance(exc, asyncpg.CheckViolationError):
        return AppException(
            "One or more values violate schedule integrity rules (e.g., assignee not in workspace or invalid time range).",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="constraint_violation",
        )
    return AppException(
        "Database request could not be completed.",
        status_code=status.HTTP_400_BAD_REQUEST,
        code="database_error",
    )


class ScheduleService:
    """Phase 5 service for hearings, tasks, calendar agenda, and in-app reminders.

    Every operation executes strictly inside `DatabaseManager.user_transaction(claims)`.
    Client-supplied `firm_id`, `created_by`, and `user_id` are never accepted.
    """

    def __init__(
        self,
        db_manager: DatabaseManager,
        schedule_repository: ScheduleRepository | None = None,
        case_repository: CaseRepository | None = None,
    ) -> None:
        self._db_manager = db_manager
        self._repo = schedule_repository or ScheduleRepository()
        self._cases = case_repository or CaseRepository()

    async def _default_firm_id(
        self, conn: asyncpg.Connection, *, claims: VerifiedJwtClaims
    ) -> UUID:
        firm_id = await self._cases.resolve_default_firm_id(conn, user_id=claims.sub)
        if firm_id is None:
            raise AppException(
                "No active workspace found for this account.",
                status_code=status.HTTP_409_CONFLICT,
                code="workspace_not_initialized",
            )
        return firm_id

    async def list_workspace_members(
        self, claims: VerifiedJwtClaims
    ) -> list[WorkspaceMemberResponse]:
        async with self._db_manager.user_transaction(claims) as conn:
            firm_id = await self._default_firm_id(conn, claims=claims)
            return await self._repo.list_workspace_members(conn, firm_id=firm_id)

    # ------------------------------------------------------------------
    # Hearings
    # ------------------------------------------------------------------

    async def list_hearings(
        self,
        claims: VerifiedJwtClaims,
        *,
        case_id: UUID | None = None,
        status_filter: str | None = None,
        scope: str = "all",
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> HearingListResponse:
        async with self._db_manager.user_transaction(claims) as conn:
            items, total = await self._repo.list_hearings(
                conn,
                case_id=case_id,
                status=status_filter,
                scope=scope,
                date_from=date_from,
                date_to=date_to,
                limit=limit,
                offset=offset,
            )
            return HearingListResponse(
                items=items, total=total, limit=limit, offset=offset
            )

    async def get_hearing(
        self, claims: VerifiedJwtClaims, *, hearing_id: UUID
    ) -> HearingResponse:
        async with self._db_manager.user_transaction(claims) as conn:
            hearing = await self._repo.get_hearing(conn, hearing_id=hearing_id)
            if hearing is None:
                raise AppException(
                    "Hearing not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="hearing_not_found",
                )
            return hearing

    async def create_hearing(
        self, claims: VerifiedJwtClaims, payload: HearingCreateRequest
    ) -> HearingResponse:
        try:
            async with self._db_manager.user_transaction(claims) as conn:
                case = await self._cases.get_case(conn, case_id=payload.case_id)
                if case is None:
                    raise AppException(
                        "Referenced case was not found in your workspace.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="case_not_found",
                    )
                values = payload.model_dump()
                if not values.get("court_name") and case.court_name:
                    values["court_name"] = case.court_name
                if not values.get("judge_name") and case.judge_name:
                    values["judge_name"] = case.judge_name
                created = await self._repo.create_hearing(
                    conn,
                    firm_id=case.firm_id,
                    created_by=claims.sub,
                    values=values,
                )
                await self._cases.create_case_event(
                    conn,
                    firm_id=case.firm_id,
                    case_id=case.id,
                    created_by=claims.sub,
                    event_type="hearing",
                    title=f"Hearing scheduled: {created.title}"[:200],
                    description=(
                        f"Scheduled for {created.scheduled_at.strftime('%Y-%m-%d %H:%M UTC')}"
                        f"{f' at {created.court_name}' if created.court_name else ''}."
                    ),
                    event_at=created.scheduled_at,
                    visibility=case.visibility,
                    metadata={
                        "hearing_id": str(created.id),
                        "status": created.status,
                        "hearing_type": created.hearing_type,
                    },
                )
                return created
        except AppException:
            raise
        except asyncpg.PostgresError as exc:
            raise _translate_pg_error(exc) from exc

    async def update_hearing(
        self,
        claims: VerifiedJwtClaims,
        *,
        hearing_id: UUID,
        payload: HearingUpdateRequest,
    ) -> HearingResponse:
        updates = payload.model_dump(exclude_unset=True)
        try:
            async with self._db_manager.user_transaction(claims) as conn:
                existing = await self._repo.get_hearing(conn, hearing_id=hearing_id)
                if existing is None:
                    raise AppException(
                        "Hearing not found.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="hearing_not_found",
                    )
                effective_start = updates.get("scheduled_at", existing.scheduled_at)
                effective_end = updates.get("end_at", existing.end_at)
                if effective_end is not None and effective_end < effective_start:
                    raise AppException(
                        "end_at must be on or after scheduled_at.",
                        status_code=status.HTTP_400_BAD_REQUEST,
                        code="invalid_time_range",
                    )
                updated = await self._repo.update_hearing(
                    conn, hearing_id=hearing_id, updates=updates
                )
                if updated is None:
                    raise AppException(
                        "Hearing not found or not permitted to update.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="hearing_not_found",
                    )
                status_changed = updated.status != existing.status
                rescheduled = updated.scheduled_at != existing.scheduled_at
                if status_changed or rescheduled:
                    case = await self._cases.get_case(conn, case_id=updated.case_id)
                    vis = case.visibility if case is not None else "firm"
                    if status_changed:
                        ev_title = f"Hearing {updated.status}: {updated.title}"[:200]
                        ev_desc = (
                            f"Hearing status changed from '{existing.status}' to '{updated.status}'."
                        )
                    else:
                        ev_title = f"Hearing rescheduled: {updated.title}"[:200]
                        ev_desc = (
                            f"Moved from {existing.scheduled_at.strftime('%Y-%m-%d %H:%M UTC')} "
                            f"to {updated.scheduled_at.strftime('%Y-%m-%d %H:%M UTC')}."
                        )
                    await self._cases.create_case_event(
                        conn,
                        firm_id=updated.firm_id,
                        case_id=updated.case_id,
                        created_by=claims.sub,
                        event_type="hearing",
                        title=ev_title,
                        description=ev_desc,
                        event_at=updated.scheduled_at,
                        visibility=vis,
                        metadata={
                            "hearing_id": str(updated.id),
                            "from_status": existing.status,
                            "to_status": updated.status,
                            "rescheduled": rescheduled,
                        },
                    )
                return updated
        except AppException:
            raise
        except asyncpg.PostgresError as exc:
            raise _translate_pg_error(exc) from exc

    async def delete_hearing(
        self, claims: VerifiedJwtClaims, *, hearing_id: UUID
    ) -> None:
        try:
            async with self._db_manager.user_transaction(claims) as conn:
                deleted = await self._repo.delete_hearing(conn, hearing_id=hearing_id)
                if not deleted:
                    raise AppException(
                        "Hearing not found or not permitted to delete.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="hearing_not_found",
                    )
        except asyncpg.PostgresError as exc:
            raise _translate_pg_error(exc) from exc

    # ------------------------------------------------------------------
    # Tasks
    # ------------------------------------------------------------------

    async def list_tasks(
        self,
        claims: VerifiedJwtClaims,
        *,
        case_id: UUID | None = None,
        hearing_id: UUID | None = None,
        status_filter: str | None = None,
        priority: str | None = None,
        due_bucket: str = "all",
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> TaskListResponse:
        async with self._db_manager.user_transaction(claims) as conn:
            items, total = await self._repo.list_tasks(
                conn,
                case_id=case_id,
                hearing_id=hearing_id,
                status=status_filter,
                priority=priority,
                due_bucket=due_bucket,
                date_from=date_from,
                date_to=date_to,
                search=search,
                limit=limit,
                offset=offset,
            )
            return TaskListResponse(
                items=items, total=total, limit=limit, offset=offset
            )

    async def get_task(
        self, claims: VerifiedJwtClaims, *, task_id: UUID
    ) -> TaskResponse:
        async with self._db_manager.user_transaction(claims) as conn:
            task = await self._repo.get_task(conn, task_id=task_id)
            if task is None:
                raise AppException(
                    "Task not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="task_not_found",
                )
            return task

    async def _resolve_and_validate_task_links(
        self,
        conn: asyncpg.Connection,
        *,
        claims: VerifiedJwtClaims,
        case_id: UUID | None,
        hearing_id: UUID | None,
        fallback_firm_id: UUID | None = None,
    ) -> tuple[UUID, UUID | None]:
        firm_id: UUID | None = fallback_firm_id
        resolved_case_id = case_id

        if case_id is not None:
            case = await self._cases.get_case(conn, case_id=case_id)
            if case is None:
                raise AppException(
                    "Selected case was not found in your workspace.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="invalid_case",
                )
            if firm_id is not None and case.firm_id != firm_id:
                raise AppException(
                    "Case does not belong to this workspace.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="cross_workspace_link",
                )
            firm_id = case.firm_id

        if hearing_id is not None:
            hearing = await self._repo.get_hearing(conn, hearing_id=hearing_id)
            if hearing is None:
                raise AppException(
                    "Selected hearing was not found in your workspace.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="invalid_hearing",
                )
            if firm_id is not None and hearing.firm_id != firm_id:
                raise AppException(
                    "Hearing does not belong to this workspace.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="cross_workspace_link",
                )
            if resolved_case_id is not None and hearing.case_id != resolved_case_id:
                raise AppException(
                    "Selected hearing does not belong to the selected case.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="hearing_case_mismatch",
                )
            firm_id = hearing.firm_id
            resolved_case_id = hearing.case_id

        if firm_id is None:
            firm_id = await self._default_firm_id(conn, claims=claims)
        return firm_id, resolved_case_id

    async def create_task(
        self, claims: VerifiedJwtClaims, payload: TaskCreateRequest
    ) -> TaskResponse:
        try:
            async with self._db_manager.user_transaction(claims) as conn:
                firm_id, resolved_case_id = await self._resolve_and_validate_task_links(
                    conn,
                    claims=claims,
                    case_id=payload.case_id,
                    hearing_id=payload.hearing_id,
                )
                values = payload.model_dump()
                values["case_id"] = resolved_case_id
                return await self._repo.create_task(
                    conn,
                    firm_id=firm_id,
                    created_by=claims.sub,
                    values=values,
                )
        except AppException:
            raise
        except asyncpg.PostgresError as exc:
            raise _translate_pg_error(exc) from exc

    async def update_task(
        self,
        claims: VerifiedJwtClaims,
        *,
        task_id: UUID,
        payload: TaskUpdateRequest,
    ) -> TaskResponse:
        updates = payload.model_dump(exclude_unset=True)
        try:
            async with self._db_manager.user_transaction(claims) as conn:
                existing = await self._repo.get_task(conn, task_id=task_id)
                if existing is None:
                    raise AppException(
                        "Task not found.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="task_not_found",
                    )

                if "case_id" in updates or "hearing_id" in updates:
                    new_case_id = updates.get("case_id", existing.case_id)
                    new_hearing_id = updates.get("hearing_id", existing.hearing_id)
                    _, resolved_case_id = await self._resolve_and_validate_task_links(
                        conn,
                        claims=claims,
                        case_id=new_case_id,
                        hearing_id=new_hearing_id,
                        fallback_firm_id=existing.firm_id,
                    )
                    updates["case_id"] = resolved_case_id

                if "status" in updates:
                    if updates["status"] == "done" and existing.completed_at is None:
                        updates["completed_at"] = datetime.now(timezone.utc)
                    elif updates["status"] != "done":
                        updates["completed_at"] = None

                updated = await self._repo.update_task(
                    conn, task_id=task_id, updates=updates
                )
                if updated is None:
                    raise AppException(
                        "Task not found or not permitted to update.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="task_not_found",
                    )
                return updated
        except AppException:
            raise
        except asyncpg.PostgresError as exc:
            raise _translate_pg_error(exc) from exc

    async def delete_task(
        self, claims: VerifiedJwtClaims, *, task_id: UUID
    ) -> None:
        try:
            async with self._db_manager.user_transaction(claims) as conn:
                deleted = await self._repo.delete_task(conn, task_id=task_id)
                if not deleted:
                    raise AppException(
                        "Task not found or not permitted to delete.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="task_not_found",
                    )
        except asyncpg.PostgresError as exc:
            raise _translate_pg_error(exc) from exc

    # ------------------------------------------------------------------
    # Reminders (in-app records only)
    # ------------------------------------------------------------------

    async def list_reminders(
        self,
        claims: VerifiedJwtClaims,
        *,
        status_filter: str | None = None,
    ) -> ReminderListResponse:
        async with self._db_manager.user_transaction(claims) as conn:
            items = await self._repo.list_reminders(conn, status=status_filter)
            return ReminderListResponse(items=items, total=len(items))

    async def create_reminder(
        self, claims: VerifiedJwtClaims, payload: ReminderCreateRequest
    ) -> ReminderResponse:
        try:
            async with self._db_manager.user_transaction(claims) as conn:
                firm_id: UUID | None = None
                case_id = payload.case_id

                if payload.case_id is not None:
                    case = await self._cases.get_case(conn, case_id=payload.case_id)
                    if case is None:
                        raise AppException(
                            "Referenced case was not found.",
                            status_code=status.HTTP_400_BAD_REQUEST,
                            code="invalid_case",
                        )
                    firm_id = case.firm_id

                if payload.hearing_id is not None:
                    hearing = await self._repo.get_hearing(
                        conn, hearing_id=payload.hearing_id
                    )
                    if hearing is None:
                        raise AppException(
                            "Referenced hearing was not found.",
                            status_code=status.HTTP_400_BAD_REQUEST,
                            code="invalid_hearing",
                        )
                    if firm_id is not None and hearing.firm_id != firm_id:
                        raise AppException(
                            "Hearing does not belong to this workspace.",
                            status_code=status.HTTP_400_BAD_REQUEST,
                            code="cross_workspace_link",
                        )
                    firm_id = hearing.firm_id
                    if case_id is None:
                        case_id = hearing.case_id

                if payload.task_id is not None:
                    task = await self._repo.get_task(conn, task_id=payload.task_id)
                    if task is None:
                        raise AppException(
                            "Referenced task was not found.",
                            status_code=status.HTTP_400_BAD_REQUEST,
                            code="invalid_task",
                        )
                    if firm_id is not None and task.firm_id != firm_id:
                        raise AppException(
                            "Task does not belong to this workspace.",
                            status_code=status.HTTP_400_BAD_REQUEST,
                            code="cross_workspace_link",
                        )
                    firm_id = task.firm_id
                    if case_id is None and task.case_id is not None:
                        case_id = task.case_id

                if firm_id is None:
                    firm_id = await self._default_firm_id(conn, claims=claims)

                values = payload.model_dump()
                values["case_id"] = case_id
                return await self._repo.create_reminder(
                    conn, firm_id=firm_id, user_id=claims.sub, values=values
                )
        except AppException:
            raise
        except asyncpg.PostgresError as exc:
            raise _translate_pg_error(exc) from exc

    async def update_reminder(
        self,
        claims: VerifiedJwtClaims,
        *,
        reminder_id: UUID,
        payload: ReminderUpdateRequest,
    ) -> ReminderResponse:
        updates = payload.model_dump(exclude_unset=True)
        try:
            async with self._db_manager.user_transaction(claims) as conn:
                existing = await self._repo.get_reminder(conn, reminder_id=reminder_id)
                if existing is None:
                    raise AppException(
                        "Reminder not found.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="reminder_not_found",
                    )
                if updates.get("status") == "dismissed":
                    updates["acknowledged_at"] = datetime.now(timezone.utc)
                updated = await self._repo.update_reminder(
                    conn, reminder_id=reminder_id, updates=updates
                )
                if updated is None:
                    raise AppException(
                        "Reminder not found or not permitted to update.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="reminder_not_found",
                    )
                return updated
        except AppException:
            raise
        except asyncpg.PostgresError as exc:
            raise _translate_pg_error(exc) from exc

    async def delete_reminder(
        self, claims: VerifiedJwtClaims, *, reminder_id: UUID
    ) -> None:
        try:
            async with self._db_manager.user_transaction(claims) as conn:
                deleted = await self._repo.delete_reminder(
                    conn, reminder_id=reminder_id
                )
                if not deleted:
                    raise AppException(
                        "Reminder not found or not permitted to delete.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="reminder_not_found",
                    )
        except asyncpg.PostgresError as exc:
            raise _translate_pg_error(exc) from exc

    # ------------------------------------------------------------------
    # Calendar Agenda
    # ------------------------------------------------------------------

    async def get_calendar_agenda(
        self,
        claims: VerifiedJwtClaims,
        *,
        date_from: datetime,
        date_to: datetime,
    ) -> CalendarAgendaResponse:
        if date_to < date_from:
            raise AppException(
                "date_to must be on or after date_from.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="invalid_date_range",
            )
        async with self._db_manager.user_transaction(claims) as conn:
            hearings, _ = await self._repo.list_hearings(
                conn, date_from=date_from, date_to=date_to, limit=200, offset=0
            )
            tasks, _ = await self._repo.list_tasks(
                conn, date_from=date_from, date_to=date_to, limit=200, offset=0
            )
            reminders = await self._repo.list_reminders(
                conn, status="pending", date_from=date_from, date_to=date_to
            )
            return CalendarAgendaResponse(
                date_from=date_from,
                date_to=date_to,
                hearings=hearings,
                tasks=tasks,
                pending_reminders=reminders,
            )
