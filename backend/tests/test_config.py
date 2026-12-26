from pydantic import SecretStr

from app.config.settings import Settings


def test_settings_normalizes_prefix_and_blank_secrets() -> None:
    settings = Settings(
        _env_file=None,
        api_v1_prefix="api/v1/",
        app_env="DEVELOPMENT",
        log_level="debug",
        supabase_url="   ",
        supabase_anon_key="  ",
        supabase_service_role_key="",
        database_url="  ",
        gemini_api_key="",
        ai_provider="  Gemini ",
    )

    assert settings.api_v1_prefix == "/api/v1"
    assert settings.app_env == "development"
    assert settings.log_level == "DEBUG"
    assert settings.supabase_url is None
    assert settings.supabase_anon_key is None
    assert settings.supabase_service_role_key is None
    assert settings.database_url is None
    assert settings.is_database_configured is False
    assert settings.is_supabase_configured is False
    assert settings.is_supabase_admin_configured is False
    assert settings.ai_provider == "gemini"
    assert settings.is_ai_configured is False


def test_settings_masks_secrets_in_repr() -> None:
    secret_dsn = "postgresql://postgres:super-secret@localhost:5432/postgres"
    settings = Settings(
        _env_file=None,
        database_url=SecretStr(secret_dsn),
        supabase_service_role_key=SecretStr("service-role-secret"),
        gemini_api_key=SecretStr("gemini-secret"),
    )

    rendered = repr(settings)
    assert "super-secret" not in rendered
    assert "service-role-secret" not in rendered
    assert "gemini-secret" not in rendered
    assert settings.is_database_configured is True
    assert settings.is_ai_configured is True


def test_settings_disables_cors_regex_in_production() -> None:
    settings = Settings(
        _env_file=None,
        app_env="production",
        debug=False,
        cors_allow_origins="https://app.casediary.example, https://admin.casediary.example",
        cors_allow_origin_regex=r"^https?://localhost(:\d+)?$",
    )

    assert settings.cors_origins == [
        "https://app.casediary.example",
        "https://admin.casediary.example",
    ]
    assert settings.effective_cors_origin_regex is None


def test_settings_separates_connect_and_command_timeouts() -> None:
    default_settings = Settings(_env_file=None)
    assert default_settings.db_connect_timeout_seconds == 5.0
    assert default_settings.db_command_timeout_seconds == 30.0

    custom_settings = Settings(
        _env_file=None,
        db_connect_timeout_seconds=3.5,
        db_command_timeout_seconds=45.0,
    )
    assert custom_settings.db_connect_timeout_seconds == 3.5
    assert custom_settings.db_command_timeout_seconds == 45.0
