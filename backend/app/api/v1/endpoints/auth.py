from fastapi import APIRouter, Depends

from app.api.deps import (
    get_current_user,
    get_database_manager,
    get_profile_repository,
)
from app.core.security import VerifiedJwtClaims
from app.database.connection import DatabaseManager
from app.repositories.profile_repository import ProfileRepository
from app.schemas.auth import AuthenticatedUserResponse

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.get(
    "/me",
    response_model=AuthenticatedUserResponse,
    summary="Get authenticated user profile and active workspaces",
)
async def get_me(
    claims: VerifiedJwtClaims = Depends(get_current_user),
    db_manager: DatabaseManager = Depends(get_database_manager),
    profile_repository: ProfileRepository = Depends(get_profile_repository),
) -> AuthenticatedUserResponse:
    async with db_manager.user_transaction(claims) as conn:
        profile = await profile_repository.get_own_profile(conn, user_id=claims.sub)
        if profile is None:
            return AuthenticatedUserResponse(
                authenticated=True,
                user_id=claims.sub,
                email=claims.email,
                email_verified=claims.email_verified,
                onboarding_required=True,
                profile=None,
                workspaces=[],
            )
        workspaces = await profile_repository.list_user_workspaces(
            conn,
            user_id=claims.sub,
            default_firm_id=profile.default_firm_id,
        )
        return AuthenticatedUserResponse(
            authenticated=True,
            user_id=claims.sub,
            email=claims.email,
            email_verified=claims.email_verified,
            onboarding_required=not profile.onboarding_completed,
            profile=profile,
            workspaces=workspaces,
        )
