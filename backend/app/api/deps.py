from fastapi import Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config.settings import Settings
from app.core.exceptions import AppException
from app.core.security import SupabaseJwtVerifier, VerifiedJwtClaims
from app.database.connection import DatabaseManager
from app.repositories.health_repository import HealthRepository
from app.repositories.profile_repository import ProfileRepository
from app.orchestrator.central_orchestrator import CentralOrchestrator
from app.services.case_management_service import CaseManagementService
from app.services.document_service import DocumentService
from app.services.embedding_service import GeminiEmbeddingClient
from app.services.gemini_service import GeminiDocumentAnalyzer
from app.services.health_service import HealthService
from app.services.legal_research_service import LegalResearchService
from app.services.onboarding_service import OnboardingService
from app.services.report_service import ReportService
from app.services.schedule_service import ScheduleService
from app.services.storage_service import SupabaseStorageClient

_bearer_scheme = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_database_manager(request: Request) -> DatabaseManager:
    return request.app.state.db_manager


def get_jwt_verifier(request: Request) -> SupabaseJwtVerifier:
    return request.app.state.jwt_verifier


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    verifier: SupabaseJwtVerifier = Depends(get_jwt_verifier),
) -> VerifiedJwtClaims:
    """Authenticate Bearer JWT and return sealed VerifiedJwtClaims."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppException(
            "Authentication credentials were not provided.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="missing_bearer_token",
        )
    token = credentials.credentials.strip()
    if not token:
        raise AppException(
            "Authentication token is empty.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="missing_bearer_token",
        )
    return await verifier.verify_token(token)


def get_health_repository(
    db_manager: DatabaseManager = Depends(get_database_manager),
) -> HealthRepository:
    return HealthRepository(db_manager=db_manager)


def get_health_service(
    settings: Settings = Depends(get_app_settings),
    health_repository: HealthRepository = Depends(get_health_repository),
) -> HealthService:
    return HealthService(settings=settings, health_repository=health_repository)


def get_profile_repository() -> ProfileRepository:
    return ProfileRepository()


def get_onboarding_service(
    db_manager: DatabaseManager = Depends(get_database_manager),
) -> OnboardingService:
    return OnboardingService(db_manager=db_manager)


def get_case_management_service(
    db_manager: DatabaseManager = Depends(get_database_manager),
) -> CaseManagementService:
    return CaseManagementService(db_manager=db_manager)


def get_storage_client(
    settings: Settings = Depends(get_app_settings),
) -> SupabaseStorageClient:
    return SupabaseStorageClient(settings=settings)


def get_gemini_analyzer(
    settings: Settings = Depends(get_app_settings),
) -> GeminiDocumentAnalyzer:
    return GeminiDocumentAnalyzer(settings=settings)


def get_document_service(
    settings: Settings = Depends(get_app_settings),
    db_manager: DatabaseManager = Depends(get_database_manager),
    storage_client: SupabaseStorageClient = Depends(get_storage_client),
    gemini_analyzer: GeminiDocumentAnalyzer = Depends(get_gemini_analyzer),
) -> DocumentService:
    return DocumentService(
        settings=settings,
        db_manager=db_manager,
        storage_client=storage_client,
        gemini_analyzer=gemini_analyzer,
    )


def get_schedule_service(
    db_manager: DatabaseManager = Depends(get_database_manager),
) -> ScheduleService:
    return ScheduleService(db_manager=db_manager)


def get_embedding_client(
    settings: Settings = Depends(get_app_settings),
) -> GeminiEmbeddingClient:
    return GeminiEmbeddingClient(settings=settings)


def get_central_orchestrator(
    settings: Settings = Depends(get_app_settings),
    db_manager: DatabaseManager = Depends(get_database_manager),
    document_service: DocumentService = Depends(get_document_service),
    embedding_client: GeminiEmbeddingClient = Depends(get_embedding_client),
) -> CentralOrchestrator:
    return CentralOrchestrator(
        settings=settings,
        db_manager=db_manager,
        document_service=document_service,
        embedding_client=embedding_client,
    )


def get_legal_research_service(
    settings: Settings = Depends(get_app_settings),
    db_manager: DatabaseManager = Depends(get_database_manager),
    storage_client: SupabaseStorageClient = Depends(get_storage_client),
    embedding_client: GeminiEmbeddingClient = Depends(get_embedding_client),
) -> LegalResearchService:
    return LegalResearchService(
        db_manager=db_manager,
        storage_client=storage_client,
        embedding_client=embedding_client,
        settings=settings,
    )


def get_report_service(
    db_manager: DatabaseManager = Depends(get_database_manager),
    storage_client: SupabaseStorageClient = Depends(get_storage_client),
) -> ReportService:
    return ReportService(
        db_manager=db_manager,
        storage_client=storage_client,
    )
