from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class WorkspaceSubscriptionSummary(BaseModel):
    """Read-only workspace plan summary (billing/payment gateway not yet active)."""

    plan_code: str
    status: str
    seat_limit: int
    storage_limit_bytes: int
    ai_token_limit_monthly: int
    billing_enabled: bool = False


class WorkspaceSummary(BaseModel):
    """Workspace membership summary returned for the authenticated user."""

    id: UUID
    name: str
    slug: str
    workspace_type: str
    role: str
    status: str
    is_default: bool
    subscription: WorkspaceSubscriptionSummary | None = None


class UserProfileSummary(BaseModel):
    """Authenticated user's own profile record."""

    id: UUID
    email: str
    full_name: str
    timezone: str
    locale: str
    onboarding_completed: bool
    default_firm_id: UUID | None = None


class AuthenticatedUserResponse(BaseModel):
    """Response payload for GET /api/v1/auth/me."""

    authenticated: bool = True
    user_id: UUID
    email: str | None = None
    email_verified: bool = False
    onboarding_required: bool
    profile: UserProfileSummary | None = None
    workspaces: list[WorkspaceSummary] = Field(default_factory=list)


class BootstrapWorkspaceRequest(BaseModel):
    """Optional display preferences for idempotent workspace provisioning.

    Identity fields (`user_id`, `email`) are strictly forbidden in the request
    body and derived exclusively from VerifiedJwtClaims.
    """

    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)


class BootstrapWorkspaceResponse(BaseModel):
    """Response payload for POST /api/v1/workspaces/bootstrap."""

    user_id: UUID
    personal_firm_id: UUID
    default_firm_id: UUID
    profile_created: bool
    firm_created: bool
    membership_id: UUID
    subscription_id: UUID
