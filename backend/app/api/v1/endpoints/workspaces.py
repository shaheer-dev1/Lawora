from fastapi import APIRouter, Depends, status

from app.api.deps import get_current_user, get_onboarding_service
from app.core.exceptions import AppException
from app.core.security import VerifiedJwtClaims
from app.schemas.auth import BootstrapWorkspaceRequest, BootstrapWorkspaceResponse
from app.services.onboarding_service import OnboardingService

router = APIRouter(prefix="/workspaces", tags=["Workspaces"])


def _resolve_display_name(
    body: BootstrapWorkspaceRequest | None, claims: VerifiedJwtClaims
) -> str:
    if body and body.full_name and body.full_name.strip():
        return body.full_name.strip()
    meta_name = claims.user_metadata.get("full_name")
    if isinstance(meta_name, str) and meta_name.strip():
        return meta_name.strip()[:120]
    if claims.email and "@" in claims.email:
        return claims.email.split("@", 1)[0][:120]
    return "Advocate"


@router.post(
    "/bootstrap",
    response_model=BootstrapWorkspaceResponse,
    summary="Idempotently provision the authenticated user's personal workspace",
)
async def bootstrap_workspace(
    body: BootstrapWorkspaceRequest | None = None,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    onboarding_service: OnboardingService = Depends(get_onboarding_service),
) -> BootstrapWorkspaceResponse:
    if not claims.email:
        raise AppException(
            "Verified token does not contain an email address required for onboarding.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="missing_verified_email",
        )

    timezone = (
        body.timezone.strip()
        if body and body.timezone and body.timezone.strip()
        else "Asia/Karachi"
    )
    full_name = _resolve_display_name(body, claims)

    # Identity fields come exclusively from cryptographically verified JWT claims.
    result = await onboarding_service.bootstrap_user_workspace(
        user_id=claims.sub,
        email=claims.email,
        full_name=full_name,
        timezone=timezone,
    )
    return BootstrapWorkspaceResponse(
        user_id=result.user_id,
        personal_firm_id=result.personal_firm_id,
        default_firm_id=result.default_firm_id,
        profile_created=result.profile_created,
        firm_created=result.firm_created,
        membership_id=result.membership_id,
        subscription_id=result.subscription_id,
    )
