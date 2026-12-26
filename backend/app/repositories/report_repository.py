from __future__ import annotations

from typing import Any
from uuid import UUID

import asyncpg

from app.schemas.reports import GeneratedReportResponse

_REPORT_SELECT = """
    r.id, r.firm_id, r.case_id,
    c.title AS case_title, c.case_number AS case_number,
    r.generated_by,
    p.full_name AS generated_by_name,
    r.report_type, r.title, r.storage_bucket, r.mime_type,
    r.file_size_bytes, r.sha256_checksum, r.visibility, r.created_at
"""


class ReportRepository:
    """Parameterized SQL repository for generated_reports under RLS and Storage tracking."""

    async def list_reports(
        self,
        conn: asyncpg.Connection,
        *,
        case_id: UUID | None = None,
        report_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[GeneratedReportResponse], int]:
        conditions: list[str] = []
        params: list[Any] = []

        if case_id is not None:
            params.append(case_id)
            conditions.append(f"r.case_id = ${len(params)}")
        if report_type is not None:
            params.append(report_type)
            conditions.append(f"r.report_type = ${len(params)}")

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        total = int(
            await conn.fetchval(
                f"SELECT count(*) FROM public.generated_reports r {where_sql}",
                *params,
            )
            or 0
        )

        params.extend([limit, offset])
        rows = await conn.fetch(
            f"""
            SELECT {_REPORT_SELECT}
            FROM public.generated_reports r
            LEFT JOIN public.cases c ON c.firm_id = r.firm_id AND c.id = r.case_id
            LEFT JOIN public.profiles p ON p.id = r.generated_by
            {where_sql}
            ORDER BY r.created_at DESC
            LIMIT ${len(params) - 1} OFFSET ${len(params)}
            """,
            *params,
        )
        return [GeneratedReportResponse(**dict(r)) for r in rows], total

    async def get_report(
        self, conn: asyncpg.Connection, *, report_id: UUID
    ) -> GeneratedReportResponse | None:
        row = await conn.fetchrow(
            f"""
            SELECT {_REPORT_SELECT}
            FROM public.generated_reports r
            LEFT JOIN public.cases c ON c.firm_id = r.firm_id AND c.id = r.case_id
            LEFT JOIN public.profiles p ON p.id = r.generated_by
            WHERE r.id = $1
            """,
            report_id,
        )
        return GeneratedReportResponse(**dict(row)) if row else None

    async def get_report_storage_info(
        self, conn: asyncpg.Connection, *, report_id: UUID
    ) -> dict[str, Any] | None:
        row = await conn.fetchrow(
            """
            SELECT r.id, r.firm_id, r.case_id, c.title AS case_title,
                   r.report_type, r.title, r.storage_bucket, r.storage_path,
                   r.mime_type, r.file_size_bytes
            FROM public.generated_reports r
            LEFT JOIN public.cases c ON c.firm_id = r.firm_id AND c.id = r.case_id
            WHERE r.id = $1
            """,
            report_id,
        )
        return dict(row) if row else None

    async def delete_report_returning_storage(
        self, conn: asyncpg.Connection, *, report_id: UUID
    ) -> dict[str, Any] | None:
        row = await conn.fetchrow(
            """
            DELETE FROM public.generated_reports
            WHERE id = $1
            RETURNING id, storage_bucket, storage_path
            """,
            report_id,
        )
        return dict(row) if row else None

    async def insert_report(
        self,
        conn: asyncpg.Connection,
        *,
        report_id: UUID,
        firm_id: UUID,
        case_id: UUID | None,
        generated_by: UUID,
        report_type: str,
        title: str,
        storage_bucket: str,
        storage_path: str,
        file_size_bytes: int,
        sha256_checksum: str,
        visibility: str,
    ) -> None:
        await conn.execute(
            """
            INSERT INTO public.generated_reports (
                id, firm_id, case_id, generated_by, report_type,
                title, storage_bucket, storage_path, mime_type,
                file_size_bytes, sha256_checksum, visibility
            )
            VALUES (
                $1, $2, $3, $4, $5,
                $6, $7, $8, 'application/pdf',
                $9, $10, $11
            )
            """,
            report_id,
            firm_id,
            case_id,
            generated_by,
            report_type,
            title,
            storage_bucket,
            storage_path,
            file_size_bytes,
            sha256_checksum,
            visibility,
        )
