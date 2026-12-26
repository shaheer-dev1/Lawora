from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_FILE_PATH = BACKEND_DIR / ".env"

AppEnvironment = Literal["development", "staging", "production", "test"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Settings(BaseSettings):
    """Centralized, environment-driven application settings."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE_PATH,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "Lawora"
    app_version: str = "0.1.0"
    app_env: AppEnvironment = "development"
    debug: bool = True
    api_v1_prefix: str = "/api/v1"
    backend_host: str = "0.0.0.0"
    backend_port: int = Field(default=8000, ge=1, le=65535)
    log_level: LogLevel = "INFO"

    # CORS
    cors_allow_origins: str = (
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:8080,http://127.0.0.1:8080"
    )
    cors_allow_origin_regex: str | None = (
        r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"
    )

    # Supabase (configured in Phase 2+; optional during Phase 1 startup)
    supabase_url: str | None = None
    supabase_anon_key: SecretStr | None = None
    # Backend-only privileged credential — NEVER expose to client apps
    supabase_service_role_key: SecretStr | None = None
    supabase_jwt_audience: str = "authenticated"
    supabase_jwt_issuer: str | None = None
    # Explicit trusted asymmetric algorithm allowlist (never derived from JWT header).
    supabase_jwt_algorithms: str = "ES256"
    supabase_jwks_cache_seconds: int = Field(default=3600, ge=30, le=86400)
    supabase_jwks_refresh_cooldown_seconds: float = Field(default=10.0, ge=0.0, le=300.0)
    supabase_jwks_timeout_seconds: float = Field(default=5.0, gt=0.0, le=30.0)

    # PostgreSQL / Supabase direct database connection
    database_url: SecretStr | None = None
    db_connect_timeout_seconds: float = Field(default=5.0, gt=0.0, le=60.0)
    db_command_timeout_seconds: float = Field(default=30.0, gt=0.0, le=300.0)
    db_pool_min_size: int = Field(default=1, ge=1, le=50)
    db_pool_max_size: int = Field(default=5, ge=1, le=100)
    db_statement_cache_size: int = Field(default=0, ge=0, le=1024)

    # AI Provider (backend-only — NEVER expose GEMINI_API_KEY to Flutter)
    ai_provider: str = "gemini"
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_embedding_dimensions: int = Field(default=768, ge=128, le=1536)
    gemini_timeout_seconds: float = Field(default=60.0, gt=0.0, le=180.0)

    # Documents (matches private Supabase Storage bucket limit: 25 MB)
    document_max_size_bytes: int = Field(default=26214400, gt=0, le=52428800)

    @field_validator("api_v1_prefix")
    @classmethod
    def normalize_api_prefix(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("API_V1_PREFIX must not be empty.")
        if not cleaned.startswith("/"):
            cleaned = f"/{cleaned}"
        if len(cleaned) > 1:
            cleaned = cleaned.rstrip("/")
        return cleaned

    @field_validator("log_level", mode="before")
    @classmethod
    def uppercase_log_level(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("app_env", mode="before")
    @classmethod
    def lowercase_app_env(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("supabase_url", "cors_allow_origin_regex", "supabase_jwt_issuer", mode="before")
    @classmethod
    def blank_str_to_none(cls, value: str | None) -> str | None:
        if isinstance(value, str) and not value.strip():
            return None
        return value.strip() if isinstance(value, str) else value

    @field_validator(
        "supabase_anon_key",
        "supabase_service_role_key",
        "database_url",
        "gemini_api_key",
        mode="before",
    )
    @classmethod
    def blank_secret_to_none(cls, value: str | SecretStr | None) -> str | SecretStr | None:
        if isinstance(value, SecretStr):
            raw = value.get_secret_value().strip()
            return SecretStr(raw) if raw else None
        if isinstance(value, str):
            stripped = value.strip()
            return stripped if stripped else None
        return value

    @field_validator("ai_provider")
    @classmethod
    def normalize_ai_provider(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("AI_PROVIDER must not be empty.")
        return cleaned

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"

    @property
    def cors_origins(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.cors_allow_origins.split(",")
            if origin.strip()
        ]

    @property
    def effective_cors_origin_regex(self) -> str | None:
        # Restrict regex-based wildcard port matching away from production unless explicitly changed.
        if self.app_env == "production":
            return None
        return self.cors_allow_origin_regex

    @property
    def database_url_value(self) -> str | None:
        if self.database_url is None:
            return None
        raw = self.database_url.get_secret_value().strip()
        return raw or None

    @property
    def is_database_configured(self) -> bool:
        return self.database_url_value is not None

    @property
    def is_supabase_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_anon_key)

    @property
    def is_supabase_admin_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_role_key)

    @property
    def effective_supabase_jwt_issuer(self) -> str | None:
        if self.supabase_jwt_issuer:
            return self.supabase_jwt_issuer.rstrip("/")
        if self.supabase_url:
            return f"{self.supabase_url.rstrip('/')}/auth/v1"
        return None

    @property
    def effective_supabase_jwks_url(self) -> str | None:
        issuer = self.effective_supabase_jwt_issuer
        if not issuer:
            return None
        return f"{issuer}/.well-known/jwks.json"

    @property
    def allowed_jwt_algorithms(self) -> tuple[str, ...]:
        supported_asymmetric = {"ES256", "ES384", "ES512", "RS256", "RS384", "RS512"}
        parsed: list[str] = []
        for raw in self.supabase_jwt_algorithms.split(","):
            alg = raw.strip().upper()
            if not alg:
                continue
            if alg not in supported_asymmetric:
                raise ValueError(
                    f"Unsupported or disallowed JWT algorithm in SUPABASE_JWT_ALGORITHMS: {alg}"
                )
            if alg not in parsed:
                parsed.append(alg)
        if not parsed:
            raise ValueError("SUPABASE_JWT_ALGORITHMS must specify at least one algorithm.")
        return tuple(parsed)

    @property
    def is_ai_configured(self) -> bool:
        if self.ai_provider == "gemini":
            return self.gemini_api_key is not None
        return False


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings loaded from environment / .env."""
    return Settings()
