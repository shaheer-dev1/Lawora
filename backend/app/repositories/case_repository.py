from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import UUID

import asyncpg

from app.schemas.case_management import (
    CaseEventResponse,
    CasePartyResponse,
    CaseSummaryResponse,
)

_CASE_SELECT_COLUMNS = """
    c.id, c.firm_id, c.owner_user_id, c.assigned_lawyer_id, c.primary_client_id,
    cl.full_name AS primary_client_name,
    c.case_number, c.title, c.description, c.case_type,
    c.court_name, c.court_location, c.jurisdiction, c.judge_name,
    c.status, c.priority, c.visibility,
    c.filing_date, c.next_hearing_at, c.closed_at,
    c.created_at, c.updated_at
"""

_PARTY_COLUMNS = """
    id, firm_id, case_id, client_id, party_role, full_name,
    organization_name, contact_email, contact_phone, advocate_name,
    notes, created_at, updated_at
"""

_EVENT_COLUMNS = """
    id, firm_id, case_id, created_by, event_type, title,
    description, event_at, visibility, metadata, created_at, updated_at
"""

_UPDATABLE_CASE_FIELDS = frozenset(
    {
        "primary_client_id",
        "assigned_lawyer_id",
        "case_number",
        "title",
        "description",
        "case_type",
        "court_name",
        "court_location",
        "jurisdiction",
        "judge_name",
        "status",
        "priority",
        "visibility",
        "filing_date",
        "next_hearing_at",
        "closed_at",
    }
)


def _decode_event_row(row: asyncpg.Record) -> CaseEventResponse:
    data = dict(row)
    raw_meta = data.get("metadata")
    if isinstance(raw_meta, str):
        try:
            data["metadata"] = json.loads(raw_meta)
        except ValueError:
            data["metadata"] = {}
    elif raw_meta is None:
        data["metadata"] = {}
    return CaseEventResponse(**data)


class CaseRepository:
    """Case, party, and event CRUD executed inside `user_transaction()`."""

    async def resolve_default_firm_id(
        self, conn: asyncpg.Connection, *, user_id: UUID
    ) -> UUID | None:
        default_firm = await conn.fetchval(
            "SELECT default_firm_id FROM public.profiles WHERE id = $1",
            user_id,
        )
        if default_firm is not None:
            is_active = await conn.fetchval(
                """
                SELECT 1
                FROM public.firm_memberships fm
                JOIN public.law_firms lf ON lf.id = fm.firm_id
                WHERE fm.firm_id = $1
                  AND fm.user_id = $2
                  AND fm.status = 'active'
                  AND lf.is_active = true
                """,
                default_firm,
                user_id,
            )
            if is_active:
                return default_firm

        return await conn.fetchval(
            """
            SELECT fm.firm_id
            FROM public.firm_memberships fm
            JOIN public.law_firms lf ON lf.id = fm.firm_id
            WHERE fm.user_id = $1
              AND fm.status = 'active'
              AND lf.is_active = true
            ORDER BY CASE WHEN lf.workspace_type = 'personal' THEN 0 ELSE 1 END,
                     lf.created_at ASC
            LIMIT 1
            """,
            user_id,
        )

    async def list_cases(
        self,
        conn: asyncpg.Connection,
        *,
        firm_id: UUID | None,
        search: str | None,
        status: str | None,
        priority: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[CaseSummaryResponse], int]:
        conditions: list[str] = []
        params: list[Any] = []

        if firm_id is not None:
            params.append(firm_id)
            conditions.append(f"c.firm_id = ${len(params)}")
        if status:
            params.append(status)
            conditions.append(f"c.status = ${len(params)}")
        if priority:
            params.append(priority)
            conditions.append(f"c.priority = ${len(params)}")
        if search:
            params.append(f"%{search.strip()}%")
            idx = len(params)
            conditions.append(
                f"(c.title ILIKE ${idx} "
                f"OR COALESCE(c.case_number, '') ILIKE ${idx} "
                f"OR COALESCE(c.court_name, '') ILIKE ${idx} "
                f"OR COALESCE(c.case_type, '') ILIKE ${idx} "
                f"OR COALESCE(cl.full_name, '') ILIKE ${idx})"
            )

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        total = int(
            await conn.fetchval(
                f"""
                SELECT count(*)
                FROM public.cases c
                LEFT JOIN public.clients cl
                  ON cl.firm_id = c.firm_id AND cl.id = c.primary_client_id
                {where_sql}
                """,
                *params,
            )
            or 0
        )

        params.extend([limit, offset])
        rows = await conn.fetch(
            f"""
            SELECT {_CASE_SELECT_COLUMNS}
            FROM public.cases c
            LEFT JOIN public.clients cl
              ON cl.firm_id = c.firm_id AND cl.id = c.primary_client_id
            {where_sql}
            ORDER BY c.updated_at DESC, c.created_at DESC
            LIMIT ${len(params) - 1} OFFSET ${len(params)}
            """,
            *params,
        )
        return [CaseSummaryResponse(**dict(r)) for r in rows], total

    async def get_case(
        self, conn: asyncpg.Connection, *, case_id: UUID
    ) -> CaseSummaryResponse | None:
        row = await conn.fetchrow(
            f"""
            SELECT {_CASE_SELECT_COLUMNS}
            FROM public.cases c
            LEFT JOIN public.clients cl
              ON cl.firm_id = c.firm_id AND cl.id = c.primary_client_id
            WHERE c.id = $1
            """,
            case_id,
        )
        return CaseSummaryResponse(**dict(row)) if row else None

    async def create_case(
        self,
        conn: asyncpg.Connection,
        *,
        firm_id: UUID,
        owner_user_id: UUID,
        values: dict[str, Any],
    ) -> CaseSummaryResponse:
        row = await conn.fetchrow(
            """
            INSERT INTO public.cases (
                firm_id, owner_user_id, assigned_lawyer_id, primary_client_id,
                case_number, title, description, case_type,
                court_name, court_location, jurisdiction, judge_name,
                status, priority, visibility, filing_date, next_hearing_at
            )
            VALUES (
                $1, $2, $3, $4,
                $5, $6, $7, $8,
                $9, $10, $11, $12,
                $13, $14, $15, $16, $17
            )
            RETURNING id
            """,
            firm_id,
            owner_user_id,
            values.get("assigned_lawyer_id"),
            values.get("primary_client_id"),
            values.get("case_number"),
            values["title"],
            values.get("description"),
            values.get("case_type", "general"),
            values.get("court_name"),
            values.get("court_location"),
            values.get("jurisdiction"),
            values.get("judge_name"),
            values.get("status", "open"),
            values.get("priority", "medium"),
            values.get("visibility", "firm"),
            values.get("filing_date"),
            values.get("next_hearing_at"),
        )
        created = await self.get_case(conn, case_id=row["id"])
        assert created is not None
        return created

    async def update_case(
        self,
        conn: asyncpg.Connection,
        *,
        case_id: UUID,
        updates: dict[str, Any],
    ) -> CaseSummaryResponse | None:
        filtered = {k: v for k, v in updates.items() if k in _UPDATABLE_CASE_FIELDS}
        if not filtered:
            return await self.get_case(conn, case_id=case_id)

        set_clauses: list[str] = []
        params: list[Any] = []
        for col, value in filtered.items():
            params.append(value)
            set_clauses.append(f"{col} = ${len(params)}")
        params.append(case_id)

        updated_id = await conn.fetchval(
            f"""
            UPDATE public.cases
            SET {', '.join(set_clauses)}
            WHERE id = ${len(params)}
            RETURNING id
            """,
            *params,
        )
        if updated_id is None:
            return None
        return await self.get_case(conn, case_id=updated_id)

    async def delete_case(
        self, conn: asyncpg.Connection, *, case_id: UUID
    ) -> bool:
        deleted = await conn.fetchval(
            "DELETE FROM public.cases WHERE id = $1 RETURNING id",
            case_id,
        )
        return deleted is not None

    # ------------------------------------------------------------------
    # Parties
    # ------------------------------------------------------------------

    async def list_case_parties(
        self, conn: asyncpg.Connection, *, case_id: UUID
    ) -> list[CasePartyResponse]:
        rows = await conn.fetch(
            f"""
            SELECT {_PARTY_COLUMNS}
            FROM public.case_parties
            WHERE case_id = $1
            ORDER BY created_at ASC
            """,
            case_id,
        )
        return [CasePartyResponse(**dict(r)) for r in rows]

    async def create_case_party(
        self,
        conn: asyncpg.Connection,
        *,
        firm_id: UUID,
        case_id: UUID,
        client_id: UUID | None,
        party_role: str,
        full_name: str,
        organization_name: str | None = None,
        contact_email: str | None = None,
        contact_phone: str | None = None,
        advocate_name: str | None = None,
        notes: str | None = None,
    ) -> CasePartyResponse:
        row = await conn.fetchrow(
            f"""
            INSERT INTO public.case_parties (
                firm_id, case_id, client_id, party_role, full_name,
                organization_name, contact_email, contact_phone,
                advocate_name, notes
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
            RETURNING {_PARTY_COLUMNS}
            """,
            firm_id,
            case_id,
            client_id,
            party_role,
            full_name,
            organization_name,
            contact_email,
            contact_phone,
            advocate_name,
            notes,
        )
        return CasePartyResponse(**dict(row))

    async def delete_case_party(
        self, conn: asyncpg.Connection, *, case_id: UUID, party_id: UUID
    ) -> bool:
        deleted = await conn.fetchval(
            """
            DELETE FROM public.case_parties
            WHERE case_id = $1 AND id = $2
            RETURNING id
            """,
            case_id,
            party_id,
        )
        return deleted is not None

    # ------------------------------------------------------------------
    # Timeline events
    # ------------------------------------------------------------------

    async def list_case_events(
        self, conn: asyncpg.Connection, *, case_id: UUID
    ) -> list[CaseEventResponse]:
        rows = await conn.fetch(
            f"""
            SELECT {_EVENT_COLUMNS}
            FROM public.case_events
            WHERE case_id = $1
            ORDER BY event_at DESC, created_at DESC
            """,
            case_id,
        )
        return [_decode_event_row(r) for r in rows]

    async def create_case_event(
        self,
        conn: asyncpg.Connection,
        *,
        firm_id: UUID,
        case_id: UUID,
        created_by: UUID,
        event_type: str,
        title: str,
        description: str | None = None,
        event_at: datetime | None = None,
        visibility: str = "firm",
        metadata: dict[str, Any] | None = None,
    ) -> CaseEventResponse:
        meta_json = json.dumps(metadata or {})
        if event_at is not None:
            row = await conn.fetchrow(
                f"""
                INSERT INTO public.case_events (
                    firm_id, case_id, created_by, event_type, title,
                    description, event_at, visibility, metadata
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9::jsonb)
                RETURNING {_EVENT_COLUMNS}
                """,
                firm_id,
                case_id,
                created_by,
                event_type,
                title,
                description,
                event_at,
                visibility,
                meta_json,
            )
        else:
            row = await conn.fetchrow(
                f"""
                INSERT INTO public.case_events (
                    firm_id, case_id, created_by, event_type, title,
                    description, visibility, metadata
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb)
                RETURNING {_EVENT_COLUMNS}
                """,
                firm_id,
                case_id,
                created_by,
                event_type,
                title,
                description,
                visibility,
                meta_json,
            )
        return _decode_event_row(row)
