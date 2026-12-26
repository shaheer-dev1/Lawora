from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import asyncpg

from app.schemas.schedule import (
    HearingResponse,
    ReminderResponse,
    TaskResponse,
    WorkspaceMemberResponse,
)

_HEARING_SELECT = """
    h.id, h.firm_id, h.case_id,
    c.title AS case_title, c.case_number AS case_number,
    h.created_by, h.assigned_lawyer_id,
    ap.full_name AS assigned_lawyer_name,
    h.title, h.hearing_type, h.court_name, h.courtroom, h.judge_name,
    h.scheduled_at, h.end_at, h.status, h.outcome_summary, h.next_hearing_at,
    h.created_at, h.updated_at
"""

_TASK_SELECT = """
    t.id, t.firm_id, t.case_id,
    c.title AS case_title, c.case_number AS case_number,
    t.hearing_id, h.title AS hearing_title,
    t.created_by, t.assigned_to,
    ap.full_name AS assigned_to_name,
    t.title, t.description, t.status, t.priority,
    t.due_at, t.completed_at, t.visibility,
    t.created_at, t.updated_at
"""

_REMINDER_SELECT = """
    r.id, r.firm_id, r.user_id,
    r.case_id, c.title AS case_title,
    r.hearing_id, h.title AS hearing_title,
    r.task_id, t.title AS task_title,
    r.title, r.remind_at, r.channel, r.status,
    r.sent_at, r.acknowledged_at, r.created_at, r.updated_at
"""

_UPDATABLE_HEARING_FIELDS = frozenset(
    {
        "title",
        "hearing_type",
        "court_name",
        "courtroom",
        "judge_name",
        "assigned_lawyer_id",
        "scheduled_at",
        "end_at",
        "status",
        "outcome_summary",
        "next_hearing_at",
    }
)

_UPDATABLE_TASK_FIELDS = frozenset(
    {
        "case_id",
        "hearing_id",
        "assigned_to",
        "title",
        "description",
        "status",
        "priority",
        "due_at",
        "completed_at",
        "visibility",
    }
)

_UPDATABLE_REMINDER_FIELDS = frozenset(
    {"title", "remind_at", "status", "acknowledged_at"}
)


def _decode_task(row: asyncpg.Record) -> TaskResponse:
    data = dict(row)
    due_at = data.get("due_at")
    status = data.get("status")
    now = datetime.now(timezone.utc)
    data["is_overdue"] = bool(
        due_at is not None
        and due_at < now
        and status in ("todo", "in_progress", "blocked")
    )
    return TaskResponse(**data)


class ScheduleRepository:
    """Parameterized SQL repository for hearings, tasks, and reminders under RLS."""

    async def list_workspace_members(
        self, conn: asyncpg.Connection, *, firm_id: UUID
    ) -> list[WorkspaceMemberResponse]:
        rows = await conn.fetch(
            """
            SELECT fm.user_id, p.full_name, p.email, fm.role
            FROM public.firm_memberships fm
            JOIN public.profiles p ON p.id = fm.user_id
            WHERE fm.firm_id = $1 AND fm.status = 'active'
            ORDER BY p.full_name ASC
            """,
            firm_id,
        )
        return [WorkspaceMemberResponse(**dict(r)) for r in rows]

    # ------------------------------------------------------------------
    # Hearings
    # ------------------------------------------------------------------

    async def list_hearings(
        self,
        conn: asyncpg.Connection,
        *,
        case_id: UUID | None = None,
        status: str | None = None,
        scope: str = "all",
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[HearingResponse], int]:
        conditions: list[str] = []
        params: list[Any] = []
        now = datetime.now(timezone.utc)

        if case_id is not None:
            params.append(case_id)
            conditions.append(f"h.case_id = ${len(params)}")
        if status is not None:
            params.append(status)
            conditions.append(f"h.status = ${len(params)}")
        if scope == "upcoming":
            params.append(now)
            conditions.append(f"h.scheduled_at >= ${len(params)}")
        elif scope == "past":
            params.append(now)
            conditions.append(f"h.scheduled_at < ${len(params)}")
        if date_from is not None:
            params.append(date_from)
            conditions.append(f"h.scheduled_at >= ${len(params)}")
        if date_to is not None:
            params.append(date_to)
            conditions.append(f"h.scheduled_at <= ${len(params)}")

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        total = int(
            await conn.fetchval(
                f"SELECT count(*) FROM public.hearings h {where_sql}",
                *params,
            )
            or 0
        )

        order_dir = "DESC" if scope == "past" else "ASC"
        params.extend([limit, offset])
        rows = await conn.fetch(
            f"""
            SELECT {_HEARING_SELECT}
            FROM public.hearings h
            LEFT JOIN public.cases c ON c.firm_id = h.firm_id AND c.id = h.case_id
            LEFT JOIN public.profiles ap ON ap.id = h.assigned_lawyer_id
            {where_sql}
            ORDER BY h.scheduled_at {order_dir}
            LIMIT ${len(params) - 1} OFFSET ${len(params)}
            """,
            *params,
        )
        return [HearingResponse(**dict(r)) for r in rows], total

    async def get_hearing(
        self, conn: asyncpg.Connection, *, hearing_id: UUID
    ) -> HearingResponse | None:
        row = await conn.fetchrow(
            f"""
            SELECT {_HEARING_SELECT}
            FROM public.hearings h
            LEFT JOIN public.cases c ON c.firm_id = h.firm_id AND c.id = h.case_id
            LEFT JOIN public.profiles ap ON ap.id = h.assigned_lawyer_id
            WHERE h.id = $1
            """,
            hearing_id,
        )
        return HearingResponse(**dict(row)) if row else None

    async def create_hearing(
        self,
        conn: asyncpg.Connection,
        *,
        firm_id: UUID,
        created_by: UUID,
        values: dict[str, Any],
    ) -> HearingResponse:
        hid = await conn.fetchval(
            """
            INSERT INTO public.hearings (
                firm_id, case_id, created_by, assigned_lawyer_id,
                title, hearing_type, court_name, courtroom, judge_name,
                scheduled_at, end_at, status, outcome_summary, next_hearing_at
            )
            VALUES (
                $1, $2, $3, $4,
                $5, $6, $7, $8, $9,
                $10, $11, $12, $13, $14
            )
            RETURNING id
            """,
            firm_id,
            values["case_id"],
            created_by,
            values.get("assigned_lawyer_id"),
            values["title"],
            values.get("hearing_type", "general"),
            values.get("court_name"),
            values.get("courtroom"),
            values.get("judge_name"),
            values["scheduled_at"],
            values.get("end_at"),
            values.get("status", "scheduled"),
            values.get("outcome_summary"),
            values.get("next_hearing_at"),
        )
        created = await self.get_hearing(conn, hearing_id=hid)
        assert created is not None
        return created

    async def update_hearing(
        self,
        conn: asyncpg.Connection,
        *,
        hearing_id: UUID,
        updates: dict[str, Any],
    ) -> HearingResponse | None:
        filtered = {
            k: v for k, v in updates.items() if k in _UPDATABLE_HEARING_FIELDS
        }
        if not filtered:
            return await self.get_hearing(conn, hearing_id=hearing_id)

        set_clauses: list[str] = []
        params: list[Any] = []
        for col, value in filtered.items():
            params.append(value)
            set_clauses.append(f"{col} = ${len(params)}")
        params.append(hearing_id)

        updated_id = await conn.fetchval(
            f"""
            UPDATE public.hearings
            SET {', '.join(set_clauses)}
            WHERE id = ${len(params)}
            RETURNING id
            """,
            *params,
        )
        if updated_id is None:
            return None
        return await self.get_hearing(conn, hearing_id=updated_id)

    async def delete_hearing(
        self, conn: asyncpg.Connection, *, hearing_id: UUID
    ) -> bool:
        deleted = await conn.fetchval(
            "DELETE FROM public.hearings WHERE id = $1 RETURNING id",
            hearing_id,
        )
        return deleted is not None

    # ------------------------------------------------------------------
    # Tasks
    # ------------------------------------------------------------------

    async def list_tasks(
        self,
        conn: asyncpg.Connection,
        *,
        case_id: UUID | None = None,
        hearing_id: UUID | None = None,
        status: str | None = None,
        priority: str | None = None,
        due_bucket: str = "all",
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[TaskResponse], int]:
        conditions: list[str] = []
        params: list[Any] = []
        now = datetime.now(timezone.utc)

        if case_id is not None:
            params.append(case_id)
            conditions.append(f"t.case_id = ${len(params)}")
        if hearing_id is not None:
            params.append(hearing_id)
            conditions.append(f"t.hearing_id = ${len(params)}")
        if status is not None:
            params.append(status)
            conditions.append(f"t.status = ${len(params)}")
        if priority is not None:
            params.append(priority)
            conditions.append(f"t.priority = ${len(params)}")
        if due_bucket == "overdue":
            params.append(now)
            conditions.append(
                f"t.due_at IS NOT NULL AND t.due_at < ${len(params)} "
                "AND t.status IN ('todo', 'in_progress', 'blocked')"
            )
        elif due_bucket == "upcoming":
            params.append(now)
            conditions.append(
                f"t.due_at IS NOT NULL AND t.due_at >= ${len(params)} "
                "AND t.status IN ('todo', 'in_progress', 'blocked')"
            )
        if date_from is not None:
            params.append(date_from)
            conditions.append(f"t.due_at >= ${len(params)}")
        if date_to is not None:
            params.append(date_to)
            conditions.append(f"t.due_at <= ${len(params)}")
        if search:
            params.append(f"%{search.strip()}%")
            idx = len(params)
            conditions.append(
                f"(t.title ILIKE ${idx} OR COALESCE(t.description, '') ILIKE ${idx})"
            )

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        total = int(
            await conn.fetchval(
                f"SELECT count(*) FROM public.tasks t {where_sql}",
                *params,
            )
            or 0
        )

        params.extend([limit, offset])
        rows = await conn.fetch(
            f"""
            SELECT {_TASK_SELECT}
            FROM public.tasks t
            LEFT JOIN public.cases c ON c.firm_id = t.firm_id AND c.id = t.case_id
            LEFT JOIN public.hearings h ON h.firm_id = t.firm_id AND h.id = t.hearing_id
            LEFT JOIN public.profiles ap ON ap.id = t.assigned_to
            {where_sql}
            ORDER BY
                CASE WHEN t.status IN ('done', 'cancelled') THEN 1 ELSE 0 END ASC,
                t.due_at ASC NULLS LAST,
                t.created_at DESC
            LIMIT ${len(params) - 1} OFFSET ${len(params)}
            """,
            *params,
        )
        return [_decode_task(r) for r in rows], total

    async def get_task(
        self, conn: asyncpg.Connection, *, task_id: UUID
    ) -> TaskResponse | None:
        row = await conn.fetchrow(
            f"""
            SELECT {_TASK_SELECT}
            FROM public.tasks t
            LEFT JOIN public.cases c ON c.firm_id = t.firm_id AND c.id = t.case_id
            LEFT JOIN public.hearings h ON h.firm_id = t.firm_id AND h.id = t.hearing_id
            LEFT JOIN public.profiles ap ON ap.id = t.assigned_to
            WHERE t.id = $1
            """,
            task_id,
        )
        return _decode_task(row) if row else None

    async def create_task(
        self,
        conn: asyncpg.Connection,
        *,
        firm_id: UUID,
        created_by: UUID,
        values: dict[str, Any],
    ) -> TaskResponse:
        status_val = values.get("status", "todo")
        completed_at = datetime.now(timezone.utc) if status_val == "done" else None
        tid = await conn.fetchval(
            """
            INSERT INTO public.tasks (
                firm_id, case_id, hearing_id, created_by, assigned_to,
                title, description, status, priority, due_at, completed_at, visibility
            )
            VALUES (
                $1, $2, $3, $4, $5,
                $6, $7, $8, $9, $10, $11, $12
            )
            RETURNING id
            """,
            firm_id,
            values.get("case_id"),
            values.get("hearing_id"),
            created_by,
            values.get("assigned_to"),
            values["title"],
            values.get("description"),
            status_val,
            values.get("priority", "medium"),
            values.get("due_at"),
            completed_at,
            values.get("visibility", "firm"),
        )
        created = await self.get_task(conn, task_id=tid)
        assert created is not None
        return created

    async def update_task(
        self,
        conn: asyncpg.Connection,
        *,
        task_id: UUID,
        updates: dict[str, Any],
    ) -> TaskResponse | None:
        filtered = {k: v for k, v in updates.items() if k in _UPDATABLE_TASK_FIELDS}
        if not filtered:
            return await self.get_task(conn, task_id=task_id)

        set_clauses: list[str] = []
        params: list[Any] = []
        for col, value in filtered.items():
            params.append(value)
            set_clauses.append(f"{col} = ${len(params)}")
        params.append(task_id)

        updated_id = await conn.fetchval(
            f"""
            UPDATE public.tasks
            SET {', '.join(set_clauses)}
            WHERE id = ${len(params)}
            RETURNING id
            """,
            *params,
        )
        if updated_id is None:
            return None
        return await self.get_task(conn, task_id=updated_id)

    async def delete_task(
        self, conn: asyncpg.Connection, *, task_id: UUID
    ) -> bool:
        deleted = await conn.fetchval(
            "DELETE FROM public.tasks WHERE id = $1 RETURNING id",
            task_id,
        )
        return deleted is not None

    # ------------------------------------------------------------------
    # Reminders
    # ------------------------------------------------------------------

    async def list_reminders(
        self,
        conn: asyncpg.Connection,
        *,
        status: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> list[ReminderResponse]:
        conditions: list[str] = []
        params: list[Any] = []

        if status is not None:
            params.append(status)
            conditions.append(f"r.status = ${len(params)}")
        if date_from is not None:
            params.append(date_from)
            conditions.append(f"r.remind_at >= ${len(params)}")
        if date_to is not None:
            params.append(date_to)
            conditions.append(f"r.remind_at <= ${len(params)}")

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        rows = await conn.fetch(
            f"""
            SELECT {_REMINDER_SELECT}
            FROM public.reminders r
            LEFT JOIN public.cases c ON c.firm_id = r.firm_id AND c.id = r.case_id
            LEFT JOIN public.hearings h ON h.firm_id = r.firm_id AND h.id = r.hearing_id
            LEFT JOIN public.tasks t ON t.firm_id = r.firm_id AND t.id = r.task_id
            {where_sql}
            ORDER BY r.remind_at ASC
            """,
            *params,
        )
        return [ReminderResponse(**dict(r)) for r in rows]

    async def get_reminder(
        self, conn: asyncpg.Connection, *, reminder_id: UUID
    ) -> ReminderResponse | None:
        row = await conn.fetchrow(
            f"""
            SELECT {_REMINDER_SELECT}
            FROM public.reminders r
            LEFT JOIN public.cases c ON c.firm_id = r.firm_id AND c.id = r.case_id
            LEFT JOIN public.hearings h ON h.firm_id = r.firm_id AND h.id = r.hearing_id
            LEFT JOIN public.tasks t ON t.firm_id = r.firm_id AND t.id = r.task_id
            WHERE r.id = $1
            """,
            reminder_id,
        )
        return ReminderResponse(**dict(row)) if row else None

    async def create_reminder(
        self,
        conn: asyncpg.Connection,
        *,
        firm_id: UUID,
        user_id: UUID,
        values: dict[str, Any],
    ) -> ReminderResponse:
        rid = await conn.fetchval(
            """
            INSERT INTO public.reminders (
                firm_id, user_id, case_id, hearing_id, task_id,
                title, remind_at, channel, status
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, 'pending')
            RETURNING id
            """,
            firm_id,
            user_id,
            values.get("case_id"),
            values.get("hearing_id"),
            values.get("task_id"),
            values["title"],
            values["remind_at"],
            values.get("channel", "in_app"),
        )
        created = await self.get_reminder(conn, reminder_id=rid)
        assert created is not None
        return created

    async def update_reminder(
        self,
        conn: asyncpg.Connection,
        *,
        reminder_id: UUID,
        updates: dict[str, Any],
    ) -> ReminderResponse | None:
        filtered = {
            k: v for k, v in updates.items() if k in _UPDATABLE_REMINDER_FIELDS
        }
        if not filtered:
            return await self.get_reminder(conn, reminder_id=reminder_id)

        set_clauses: list[str] = []
        params: list[Any] = []
        for col, value in filtered.items():
            params.append(value)
            set_clauses.append(f"{col} = ${len(params)}")
        params.append(reminder_id)

        updated_id = await conn.fetchval(
            f"""
            UPDATE public.reminders
            SET {', '.join(set_clauses)}
            WHERE id = ${len(params)}
            RETURNING id
            """,
            *params,
        )
        if updated_id is None:
            return None
        return await self.get_reminder(conn, reminder_id=updated_id)

    async def delete_reminder(
        self, conn: asyncpg.Connection, *, reminder_id: UUID
    ) -> bool:
        deleted = await conn.fetchval(
            "DELETE FROM public.reminders WHERE id = $1 RETURNING id",
            reminder_id,
        )
        return deleted is not None
