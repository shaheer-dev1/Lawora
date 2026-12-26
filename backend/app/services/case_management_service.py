from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import asyncpg
from fastapi import status

from app.core.exceptions import AppException
from app.core.security import VerifiedJwtClaims
from app.database.connection import DatabaseManager
from app.repositories.case_repository import CaseRepository
from app.repositories.client_repository import ClientRepository
from app.schemas.case_management import (
    CaseCreateRequest,
    CaseDetailResponse,
    CaseEventCreateRequest,
    CaseEventResponse,
    CaseListResponse,
    CasePartyCreateRequest,
    CasePartyResponse,
    CaseSummaryResponse,
    CaseUpdateRequest,
    ClientCreateRequest,
    ClientListResponse,
    ClientResponse,
    ClientUpdateRequest,
)


def _translate_pg_error(exc: asyncpg.PostgresError) -> AppException:
    if isinstance(exc, asyncpg.UniqueViolationError):
        return AppException(
            "A record with the same unique identifier (such as case number) already exists.",
            status_code=status.HTTP_409_CONFLICT,
            code="duplicate_resource",
        )
    if isinstance(exc, asyncpg.ForeignKeyViolationError):
        return AppException(
            "Referenced client, case, or workspace record was not found in this workspace.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="invalid_reference",
        )
    if isinstance(exc, asyncpg.InsufficientPrivilegeError):
        return AppException(
            "You do not have permission to perform this action.",
            status_code=status.HTTP_403_FORBIDDEN,
            code="forbidden",
        )
    if isinstance(exc, asyncpg.CheckViolationError):
        return AppException(
            "One or more provided values violate workspace integrity rules.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="constraint_violation",
        )
    return AppException(
        "Database request could not be completed.",
        status_code=status.HTTP_400_BAD_REQUEST,
        code="database_error",
    )


class CaseManagementService:
    """Application service for Phase 3 clients, cases, parties, and timeline events.

    Every operation runs inside `DatabaseManager.user_transaction(claims)` so
    PostgreSQL RLS enforces tenant isolation, roles, and private visibility.
    """

    def __init__(
        self,
        db_manager: DatabaseManager,
        client_repository: ClientRepository | None = None,
        case_repository: CaseRepository | None = None,
    ) -> None:
        self._db_manager = db_manager
        self._clients = client_repository or ClientRepository()
        self._cases = case_repository or CaseRepository()

    async def _resolve_firm_id(
        self,
        conn: asyncpg.Connection,
        *,
        claims: VerifiedJwtClaims,
        requested_firm_id: UUID | None,
    ) -> UUID:
        if requested_firm_id is not None:
            return requested_firm_id
        firm_id = await self._cases.resolve_default_firm_id(conn, user_id=claims.sub)
        if firm_id is None:
            raise AppException(
                "No active workspace found for this account. Complete workspace setup first.",
                status_code=status.HTTP_409_CONFLICT,
                code="workspace_not_initialized",
            )
        return firm_id

    # ------------------------------------------------------------------
    # Clients
    # ------------------------------------------------------------------

    async def list_clients(
        self,
        claims: VerifiedJwtClaims,
        *,
        firm_id: UUID | None = None,
        search: str | None = None,
        include_archived: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> ClientListResponse:
        async with self._db_manager.user_transaction(claims) as conn:
            resolved_firm = (
                firm_id
                if firm_id is not None
                else await self._cases.resolve_default_firm_id(conn, user_id=claims.sub)
            )
            items, total = await self._clients.list_clients(
                conn,
                firm_id=resolved_firm,
                search=search,
                include_archived=include_archived,
                limit=limit,
                offset=offset,
            )
            return ClientListResponse(
                items=items, total=total, limit=limit, offset=offset
            )

    async def get_client(
        self, claims: VerifiedJwtClaims, *, client_id: UUID
    ) -> ClientResponse:
        async with self._db_manager.user_transaction(claims) as conn:
            client = await self._clients.get_client(conn, client_id=client_id)
            if client is None:
                raise AppException(
                    "Client not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="client_not_found",
                )
            return client

    async def create_client(
        self, claims: VerifiedJwtClaims, payload: ClientCreateRequest
    ) -> ClientResponse:
        try:
            async with self._db_manager.user_transaction(claims) as conn:
                firm_id = await self._resolve_firm_id(
                    conn, claims=claims, requested_firm_id=payload.firm_id
                )
                return await self._clients.create_client(
                    conn,
                    firm_id=firm_id,
                    owner_user_id=claims.sub,
                    client_type=payload.client_type,
                    full_name=payload.full_name,
                    email=payload.email,
                    phone=payload.phone,
                    address=payload.address,
                    identification_ref=payload.identification_ref,
                    notes=payload.notes,
                )
        except asyncpg.PostgresError as exc:
            raise _translate_pg_error(exc) from exc

    async def update_client(
        self,
        claims: VerifiedJwtClaims,
        *,
        client_id: UUID,
        payload: ClientUpdateRequest,
    ) -> ClientResponse:
        updates = payload.model_dump(exclude_unset=True)
        try:
            async with self._db_manager.user_transaction(claims) as conn:
                updated = await self._clients.update_client(
                    conn, client_id=client_id, updates=updates
                )
                if updated is None:
                    raise AppException(
                        "Client not found.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="client_not_found",
                    )
                return updated
        except asyncpg.PostgresError as exc:
            raise _translate_pg_error(exc) from exc

    async def delete_client(
        self, claims: VerifiedJwtClaims, *, client_id: UUID
    ) -> None:
        try:
            async with self._db_manager.user_transaction(claims) as conn:
                deleted = await self._clients.delete_client(conn, client_id=client_id)
                if not deleted:
                    raise AppException(
                        "Client not found or not permitted to delete.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="client_not_found",
                    )
        except asyncpg.PostgresError as exc:
            raise _translate_pg_error(exc) from exc

    # ------------------------------------------------------------------
    # Cases
    # ------------------------------------------------------------------

    async def list_cases(
        self,
        claims: VerifiedJwtClaims,
        *,
        firm_id: UUID | None = None,
        search: str | None = None,
        status_filter: str | None = None,
        priority: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> CaseListResponse:
        async with self._db_manager.user_transaction(claims) as conn:
            resolved_firm = (
                firm_id
                if firm_id is not None
                else await self._cases.resolve_default_firm_id(conn, user_id=claims.sub)
            )
            items, total = await self._cases.list_cases(
                conn,
                firm_id=resolved_firm,
                search=search,
                status=status_filter,
                priority=priority,
                limit=limit,
                offset=offset,
            )
            return CaseListResponse(
                items=items, total=total, limit=limit, offset=offset
            )

    async def get_case_detail(
        self, claims: VerifiedJwtClaims, *, case_id: UUID
    ) -> CaseDetailResponse:
        async with self._db_manager.user_transaction(claims) as conn:
            summary = await self._cases.get_case(conn, case_id=case_id)
            if summary is None:
                raise AppException(
                    "Case not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="case_not_found",
                )
            primary_client = (
                await self._clients.get_client(conn, client_id=summary.primary_client_id)
                if summary.primary_client_id is not None
                else None
            )
            parties = await self._cases.list_case_parties(conn, case_id=case_id)
            events = await self._cases.list_case_events(conn, case_id=case_id)
            return CaseDetailResponse(
                **summary.model_dump(),
                primary_client=primary_client,
                parties=parties,
                events=events,
            )

    async def create_case(
        self, claims: VerifiedJwtClaims, payload: CaseCreateRequest
    ) -> CaseDetailResponse:
        try:
            async with self._db_manager.user_transaction(claims) as conn:
                firm_id = await self._resolve_firm_id(
                    conn, claims=claims, requested_firm_id=payload.firm_id
                )

                primary_client: ClientResponse | None = None
                primary_client_id = payload.primary_client_id

                if payload.new_client is not None:
                    primary_client = await self._clients.create_client(
                        conn,
                        firm_id=firm_id,
                        owner_user_id=claims.sub,
                        client_type=payload.new_client.client_type,
                        full_name=payload.new_client.full_name,
                        email=payload.new_client.email,
                        phone=payload.new_client.phone,
                        address=payload.new_client.address,
                        identification_ref=payload.new_client.identification_ref,
                        notes=payload.new_client.notes,
                    )
                    primary_client_id = primary_client.id
                elif primary_client_id is not None:
                    primary_client = await self._clients.get_client(
                        conn, client_id=primary_client_id
                    )
                    if primary_client is None or primary_client.firm_id != firm_id:
                        raise AppException(
                            "Selected client was not found in this workspace.",
                            status_code=status.HTTP_400_BAD_REQUEST,
                            code="invalid_client",
                        )

                case_values = payload.model_dump(exclude={"firm_id", "new_client"})
                case_values["primary_client_id"] = primary_client_id
                created = await self._cases.create_case(
                    conn,
                    firm_id=firm_id,
                    owner_user_id=claims.sub,
                    values=case_values,
                )

                parties: list[CasePartyResponse] = []
                if primary_client is not None:
                    party = await self._cases.create_case_party(
                        conn,
                        firm_id=firm_id,
                        case_id=created.id,
                        client_id=primary_client.id,
                        party_role="client",
                        full_name=primary_client.full_name,
                        organization_name=(
                            primary_client.full_name
                            if primary_client.client_type == "organization"
                            else None
                        ),
                        contact_email=primary_client.email,
                        contact_phone=primary_client.phone,
                    )
                    parties.append(party)

                initial_event_type = "filing" if created.filing_date else "note"
                initial_event_at = (
                    datetime.combine(
                        created.filing_date,
                        datetime.min.time(),
                        tzinfo=timezone.utc,
                    )
                    if created.filing_date
                    else None
                )
                event = await self._cases.create_case_event(
                    conn,
                    firm_id=firm_id,
                    case_id=created.id,
                    created_by=claims.sub,
                    event_type=initial_event_type,
                    title="Case created",
                    description=(
                        f"Case opened with status '{created.status}' "
                        f"and priority '{created.priority}'."
                    ),
                    event_at=initial_event_at,
                    visibility=created.visibility,
                    metadata={"status": created.status, "priority": created.priority},
                )

                return CaseDetailResponse(
                    **created.model_dump(),
                    primary_client=primary_client,
                    parties=parties,
                    events=[event],
                )
        except AppException:
            raise
        except asyncpg.PostgresError as exc:
            raise _translate_pg_error(exc) from exc

    async def update_case(
        self,
        claims: VerifiedJwtClaims,
        *,
        case_id: UUID,
        payload: CaseUpdateRequest,
    ) -> CaseSummaryResponse:
        updates = payload.model_dump(exclude_unset=True)
        try:
            async with self._db_manager.user_transaction(claims) as conn:
                existing = await self._cases.get_case(conn, case_id=case_id)
                if existing is None:
                    raise AppException(
                        "Case not found.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="case_not_found",
                    )

                if (
                    "primary_client_id" in updates
                    and updates["primary_client_id"] is not None
                ):
                    client = await self._clients.get_client(
                        conn, client_id=updates["primary_client_id"]
                    )
                    if client is None or client.firm_id != existing.firm_id:
                        raise AppException(
                            "Selected client was not found in this workspace.",
                            status_code=status.HTTP_400_BAD_REQUEST,
                            code="invalid_client",
                        )

                if (
                    "status" in updates
                    and updates["status"] == "closed"
                    and "closed_at" not in updates
                    and existing.closed_at is None
                ):
                    updates["closed_at"] = datetime.now(timezone.utc)

                updated = await self._cases.update_case(
                    conn, case_id=case_id, updates=updates
                )
                if updated is None:
                    raise AppException(
                        "Case not found or not permitted to update.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="case_not_found",
                    )

                if "status" in updates and updated.status != existing.status:
                    await self._cases.create_case_event(
                        conn,
                        firm_id=updated.firm_id,
                        case_id=updated.id,
                        created_by=claims.sub,
                        event_type="status_change",
                        title=f"Status changed to {updated.status}",
                        description=(
                            f"Case status updated from '{existing.status}' "
                            f"to '{updated.status}'."
                        ),
                        visibility=updated.visibility,
                        metadata={"from": existing.status, "to": updated.status},
                    )
                return updated
        except AppException:
            raise
        except asyncpg.PostgresError as exc:
            raise _translate_pg_error(exc) from exc

    async def delete_case(
        self, claims: VerifiedJwtClaims, *, case_id: UUID
    ) -> None:
        try:
            async with self._db_manager.user_transaction(claims) as conn:
                deleted = await self._cases.delete_case(conn, case_id=case_id)
                if not deleted:
                    raise AppException(
                        "Case not found or not permitted to delete.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="case_not_found",
                    )
        except asyncpg.PostgresError as exc:
            raise _translate_pg_error(exc) from exc

    # ------------------------------------------------------------------
    # Parties & Events
    # ------------------------------------------------------------------

    async def add_case_party(
        self,
        claims: VerifiedJwtClaims,
        *,
        case_id: UUID,
        payload: CasePartyCreateRequest,
    ) -> CasePartyResponse:
        try:
            async with self._db_manager.user_transaction(claims) as conn:
                case = await self._cases.get_case(conn, case_id=case_id)
                if case is None:
                    raise AppException(
                        "Case not found.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="case_not_found",
                    )
                return await self._cases.create_case_party(
                    conn,
                    firm_id=case.firm_id,
                    case_id=case.id,
                    client_id=payload.client_id,
                    party_role=payload.party_role,
                    full_name=payload.full_name,
                    organization_name=payload.organization_name,
                    contact_email=payload.contact_email,
                    contact_phone=payload.contact_phone,
                    advocate_name=payload.advocate_name,
                    notes=payload.notes,
                )
        except AppException:
            raise
        except asyncpg.PostgresError as exc:
            raise _translate_pg_error(exc) from exc

    async def delete_case_party(
        self,
        claims: VerifiedJwtClaims,
        *,
        case_id: UUID,
        party_id: UUID,
    ) -> None:
        try:
            async with self._db_manager.user_transaction(claims) as conn:
                deleted = await self._cases.delete_case_party(
                    conn, case_id=case_id, party_id=party_id
                )
                if not deleted:
                    raise AppException(
                        "Case party not found or not permitted to delete.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="party_not_found",
                    )
        except asyncpg.PostgresError as exc:
            raise _translate_pg_error(exc) from exc

    async def add_case_event(
        self,
        claims: VerifiedJwtClaims,
        *,
        case_id: UUID,
        payload: CaseEventCreateRequest,
    ) -> CaseEventResponse:
        try:
            async with self._db_manager.user_transaction(claims) as conn:
                case = await self._cases.get_case(conn, case_id=case_id)
                if case is None:
                    raise AppException(
                        "Case not found.",
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="case_not_found",
                    )
                return await self._cases.create_case_event(
                    conn,
                    firm_id=case.firm_id,
                    case_id=case.id,
                    created_by=claims.sub,
                    event_type=payload.event_type,
                    title=payload.title,
                    description=payload.description,
                    event_at=payload.event_at,
                    visibility=payload.visibility,
                    metadata=payload.metadata,
                )
        except AppException:
            raise
        except asyncpg.PostgresError as exc:
            raise _translate_pg_error(exc) from exc
