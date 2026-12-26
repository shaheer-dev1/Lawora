import re
import secrets
from dataclasses import dataclass
from uuid import UUID

import asyncpg

_SLUG_SANITIZE_RE = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class BootstrapWorkspaceResult:
    """Result returned by idempotent workspace onboarding provisioning."""

    user_id: UUID
    profile_created: bool
    personal_firm_id: UUID
    firm_created: bool
    membership_id: UUID
    subscription_id: UUID
    default_firm_id: UUID


def _build_personal_slug(user_id: UUID) -> str:
    prefix = _SLUG_SANITIZE_RE.sub("", str(user_id).lower())[:12]
    suffix = secrets.token_hex(4)
    return f"personal-{prefix}-{suffix}"


class WorkspaceRepository:
    """Database operations for workspace onboarding provisioning."""

    async def bootstrap_personal_workspace(
        self,
        conn: asyncpg.Connection,
        *,
        user_id: UUID,
        email: str,
        full_name: str,
        timezone: str = "Asia/Karachi",
    ) -> BootstrapWorkspaceResult:
        """Atomically and idempotently provision a user's personal workspace.

        Must be called inside `DatabaseManager.system_transaction()`.
        """
        # Serialize concurrent bootstrap retries for the same user.
        await conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
            str(user_id),
        )

        profile_row = await conn.fetchrow(
            """
            INSERT INTO public.profiles (id, full_name, email, timezone, onboarding_completed)
            VALUES ($1, $2, $3, $4, false)
            ON CONFLICT (id) DO NOTHING
            RETURNING id, default_firm_id
            """,
            user_id,
            full_name.strip() or "Advocate",
            email.strip().lower(),
            timezone,
        )
        profile_created = profile_row is not None
        if profile_row is None:
            profile_row = await conn.fetchrow(
                "SELECT id, default_firm_id FROM public.profiles WHERE id = $1",
                user_id,
            )

        existing_firm_id = await conn.fetchval(
            """
            SELECT id
            FROM public.law_firms
            WHERE owner_user_id = $1 AND workspace_type = 'personal'
            """,
            user_id,
        )

        firm_created = False
        if existing_firm_id is None:
            workspace_name = f"{full_name.strip() or 'Personal'} Workspace"
            for _attempt in range(5):
                slug = _build_personal_slug(user_id)
                firm_id = await conn.fetchval(
                    """
                    INSERT INTO public.law_firms (name, slug, workspace_type, owner_user_id)
                    VALUES ($1, $2, 'personal', $3)
                    ON CONFLICT (slug) DO NOTHING
                    RETURNING id
                    """,
                    workspace_name,
                    slug,
                    user_id,
                )
                if firm_id is not None:
                    existing_firm_id = firm_id
                    firm_created = True
                    break
            if existing_firm_id is None:
                raise RuntimeError("Failed to generate a unique workspace slug.")

        membership_id = await conn.fetchval(
            """
            INSERT INTO public.firm_memberships (firm_id, user_id, role, status, joined_at)
            VALUES ($1, $2, 'owner', 'active', now())
            ON CONFLICT (firm_id, user_id) WHERE user_id IS NOT NULL DO NOTHING
            RETURNING id
            """,
            existing_firm_id,
            user_id,
        )
        if membership_id is None:
            membership_id = await conn.fetchval(
                """
                SELECT id FROM public.firm_memberships
                WHERE firm_id = $1 AND user_id = $2
                """,
                existing_firm_id,
                user_id,
            )

        subscription_id = await conn.fetchval(
            """
            INSERT INTO public.subscriptions (firm_id, plan_code, status)
            VALUES ($1, 'free', 'active')
            ON CONFLICT (firm_id) DO NOTHING
            RETURNING id
            """,
            existing_firm_id,
        )
        if subscription_id is None:
            subscription_id = await conn.fetchval(
                "SELECT id FROM public.subscriptions WHERE firm_id = $1",
                existing_firm_id,
            )

        default_firm_id = profile_row["default_firm_id"] or existing_firm_id
        await conn.execute(
            """
            UPDATE public.profiles
            SET default_firm_id = COALESCE(default_firm_id, $2),
                onboarding_completed = true
            WHERE id = $1
            """,
            user_id,
            existing_firm_id,
        )

        return BootstrapWorkspaceResult(
            user_id=user_id,
            profile_created=profile_created,
            personal_firm_id=existing_firm_id,
            firm_created=firm_created,
            membership_id=membership_id,
            subscription_id=subscription_id,
            default_firm_id=default_firm_id,
        )
