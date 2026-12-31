import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import Depends, FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.deps import get_health_service
from app.api.v1.router import api_v1_router
from app.config.settings import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.core.security import SupabaseJwtVerifier
from app.database.connection import DatabaseManager
from app.schemas.common import AppInfoResponse
from app.services.health_service import HealthService

logger = logging.getLogger("casediary.app")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)

    db_manager = DatabaseManager(settings=resolved_settings)
    jwt_verifier = SupabaseJwtVerifier(settings=resolved_settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "application_starting",
            extra={
                "app_name": resolved_settings.app_name,
                "version": resolved_settings.app_version,
                "environment": resolved_settings.app_env,
                "database_configured": resolved_settings.is_database_configured,
                "supabase_configured": resolved_settings.is_supabase_configured,
                "jwt_algorithms": list(resolved_settings.allowed_jwt_algorithms),
                "ai_provider": resolved_settings.ai_provider,
                "ai_configured": resolved_settings.is_ai_configured,
            },
        )
        await db_manager.connect()
        if resolved_settings.is_ai_configured and resolved_settings.gemini_api_key:
            try:
                from app.services.gemini_client import get_shared_gemini_client

                get_shared_gemini_client(
                    api_key=resolved_settings.gemini_api_key.get_secret_value(),
                    timeout_seconds=resolved_settings.gemini_timeout_seconds,
                )
            except Exception:
                logger.warning("gemini_client_prewarm_skipped")
        try:
            yield
        finally:
            await jwt_verifier.aclose()
            await db_manager.disconnect()
            logger.info("application_stopped")

    app = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        description="Smart Legal Case Management & Multi-Agent AI Assistant API",
        docs_url="/docs" if resolved_settings.debug else None,
        redoc_url="/redoc" if resolved_settings.debug else None,
        openapi_url="/openapi.json" if resolved_settings.debug else None,
        lifespan=lifespan,
    )

    app.state.settings = resolved_settings
    app.state.db_manager = db_manager
    app.state.jwt_verifier = jwt_verifier

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_origin_regex=resolved_settings.effective_cors_origin_regex,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Accept", "Content-Type", "Authorization", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(RequestContextMiddleware)

    register_exception_handlers(app)

    @app.get(
        "/",
        response_model=AppInfoResponse,
        tags=["Root"],
        summary="Application info",
    )
    async def get_root(
        health_service: HealthService = Depends(get_health_service),
    ) -> AppInfoResponse:
        return health_service.get_app_info()

    @app.head("/", include_in_schema=False)
    async def head_root() -> Response:
        # Render and uptime probes send HEAD /; return 200 instead of 405 noise.
        return Response(status_code=200)

    app.include_router(api_v1_router, prefix=resolved_settings.api_v1_prefix)

    return app


app = create_app()
