from __future__ import annotations

from typing import Any
from uuid import UUID

import asyncpg

from app.schemas.case_management import ClientResponse

_CLIENT_COLUMNS = """
    id, firm_id, owner_user_id, client_type, full_name,
    email, phone, address, identification_ref, notes,
    is_archived, created_at, updated_at
"""

_UPDATABLE_CLIENT_FIELDS = frozenset(
    {
        "client_type",
        "full_name",
        "email",
        "phone",
        "address",
        "identification_ref",
        "notes",
        "is_archived",
    }
)


class ClientRepository:
    """Client CRUD queries executed exclusively inside `user_transaction()`."""

    async def list_clients(
        self,
        conn: asyncpg.Connection,
        *,
        firm_id: UUID | None,
        search: str | None,
        include_archived: bool,
        limit: int,
        offset: int,
    ) -> tuple[list[ClientResponse], int]:
        conditions: list[str] = []
        params: list[Any] = []

        if firm_id is not None:
            params.append(firm_id)
            conditions.append(f"firm_id = ${len(params)}")
        if not include_archived:
            conditions.append("NOT is_archived")
        if search:
            params.append(f"%{search.strip()}%")
            idx = len(params)
            conditions.append(
                f"(full_name ILIKE ${idx} OR COALESCE(email, '') ILIKE ${idx} "
                f"OR COALESCE(phone, '') ILIKE ${idx})"
            )

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        total = int(
            await conn.fetchval(
                f"SELECT count(*) FROM public.clients {where_sql}",
                *params,
            )
            or 0
        )

        params.extend([limit, offset])
        rows = await conn.fetch(
            f"""
            SELECT {_CLIENT_COLUMNS}
            FROM public.clients
            {where_sql}
            ORDER BY is_archived ASC, lower(full_name) ASC, created_at DESC
            LIMIT ${len(params) - 1} OFFSET ${len(params)}
            """,
            *params,
        )
        return [ClientResponse(**dict(r)) for r in rows], total

    async def get_client(
        self, conn: asyncpg.Connection, *, client_id: UUID
    ) -> ClientResponse | None:
        row = await conn.fetchrow(
            f"SELECT {_CLIENT_COLUMNS} FROM public.clients WHERE id = $1",
            client_id,
        )
        return ClientResponse(**dict(row)) if row else None

    async def create_client(
        self,
        conn: asyncpg.Connection,
        *,
        firm_id: UUID,
        owner_user_id: UUID,
        client_type: str,
        full_name: str,
        email: str | None,
        phone: str | None,
        address: str | None,
        identification_ref: str | None,
        notes: str | None,
    ) -> ClientResponse:
        row = await conn.fetchrow(
            f"""
            INSERT INTO public.clients (
                firm_id, owner_user_id, client_type, full_name,
                email, phone, address, identification_ref, notes
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
            RETURNING {_CLIENT_COLUMNS}
            """,
            firm_id,
            owner_user_id,
            client_type,
            full_name,
            email,
            phone,
            address,
            identification_ref,
            notes,
        )
        return ClientResponse(**dict(row))

    async def update_client(
        self,
        conn: asyncpg.Connection,
        *,
        client_id: UUID,
        updates: dict[str, Any],
    ) -> ClientResponse | None:
        filtered = {k: v for k, v in updates.items() if k in _UPDATABLE_CLIENT_FIELDS}
        if not filtered:
            return await self.get_client(conn, client_id=client_id)

        set_clauses: list[str] = []
        params: list[Any] = []
        for col, value in filtered.items():
            params.append(value)
            set_clauses.append(f"{col} = ${len(params)}")
        params.append(client_id)

        row = await conn.fetchrow(
            f"""
            UPDATE public.clients
            SET {', '.join(set_clauses)}
            WHERE id = ${len(params)}
            RETURNING {_CLIENT_COLUMNS}
            """,
            *params,
        )
        return ClientResponse(**dict(row)) if row else None

    async def delete_client(
        self, conn: asyncpg.Connection, *, client_id: UUID
    ) -> bool:
        deleted = await conn.fetchval(
            "DELETE FROM public.clients WHERE id = $1 RETURNING id",
            client_id,
        )
        return deleted is not None
