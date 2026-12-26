from uuid import UUID

import asyncpg

from app.schemas.auth import (
    UserProfileSummary,
    WorkspaceSubscriptionSummary,
    WorkspaceSummary,
)


class ProfileRepository:
    """User-scoped profile and workspace reads executed inside `user_transaction()`."""

    async def get_own_profile(
        self, conn: asyncpg.Connection, *, user_id: UUID
    ) -> UserProfileSummary | None:
        row = await conn.fetchrow(
            """
            SELECT
                id,
                email,
                full_name,
                timezone,
                locale,
                onboarding_completed,
                default_firm_id
            FROM public.profiles
            WHERE id = $1
            """,
            user_id,
        )
        if row is None:
            return None
        return UserProfileSummary(**dict(row))

    async def list_user_workspaces(
        self,
        conn: asyncpg.Connection,
        *,
        user_id: UUID,
        default_firm_id: UUID | None,
    ) -> list[WorkspaceSummary]:
        rows = await conn.fetch(
            """
            SELECT
                lf.id,
                lf.name,
                lf.slug,
                lf.workspace_type,
                fm.role,
                fm.status,
                (lf.id = $2) AS is_default,
                sub.plan_code,
                sub.status AS subscription_status,
                sub.seat_limit,
                sub.storage_limit_bytes,
                sub.ai_token_limit_monthly
            FROM public.firm_memberships fm
            JOIN public.law_firms lf ON lf.id = fm.firm_id
            LEFT JOIN LATERAL (
                SELECT
                    s.plan_code,
                    s.status,
                    s.seat_limit,
                    s.storage_limit_bytes,
                    s.ai_token_limit_monthly
                FROM public.subscriptions s
                WHERE s.firm_id = lf.id
                ORDER BY s.updated_at DESC
                LIMIT 1
            ) sub ON true
            WHERE fm.user_id = $1
              AND fm.status = 'active'
              AND lf.is_active = true
            ORDER BY
                CASE WHEN lf.workspace_type = 'personal' THEN 0 ELSE 1 END,
                lf.created_at ASC
            """,
            user_id,
            default_firm_id,
        )
        result: list[WorkspaceSummary] = []
        for row in rows:
            subscription = None
            if row["plan_code"] is not None:
                subscription = WorkspaceSubscriptionSummary(
                    plan_code=row["plan_code"],
                    status=row["subscription_status"],
                    seat_limit=row["seat_limit"],
                    storage_limit_bytes=row["storage_limit_bytes"],
                    ai_token_limit_monthly=row["ai_token_limit_monthly"],
                    billing_enabled=False,
                )
            result.append(
                WorkspaceSummary(
                    id=row["id"],
                    name=row["name"],
                    slug=row["slug"],
                    workspace_type=row["workspace_type"],
                    role=row["role"],
                    status=row["status"],
                    is_default=row["is_default"],
                    subscription=subscription,
                )
            )
        return result
