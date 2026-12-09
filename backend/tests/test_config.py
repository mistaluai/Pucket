from core.config import Settings, get_settings


def test_settings_defaults(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for var in (
        "APP_NAME",
        "ENVIRONMENT",
        "DEBUG",
        "DATABASE_URL",
        "JWT_SECRET_KEY",
        "JWT_ALGORITHM",
        "JWT_ACCESS_TOKEN_EXPIRE_MINUTES",
        "CORS_ORIGINS",
    ):
        monkeypatch.delenv(var, raising=False)

    settings = Settings()

    assert settings.app_name == "Prompt Service"
    assert settings.environment == "development"
    assert settings.debug is False
    assert (
        settings.database_url
        == "postgresql+asyncpg://postgres:postgres@localhost:5432/pelt"
    )
    assert settings.jwt_algorithm == "HS256"
    assert settings.jwt_access_token_expire_minutes == 30
    assert settings.cors_origins == ["*"]


def test_settings_reads_env_and_dotenv(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text(
        "\n".join(
            [
                "ENVIRONMENT=staging",
                "DEBUG=true",
                "DATABASE_URL=sqlite+aiosqlite:///./app.db",
                "JWT_SECRET_KEY=dotenv-secret",
                "CORS_ORIGINS=http://localhost:3000, https://app.example.com",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("JWT_SECRET_KEY", "env-secret")

    settings = Settings()

    assert settings.environment == "staging"
    assert settings.debug is True
    assert settings.database_url == "sqlite+aiosqlite:///./app.db"
    assert settings.jwt_secret_key == "env-secret"
    assert settings.cors_origins == [
        "http://localhost:3000",
        "https://app.example.com",
    ]


def test_get_settings_is_cached(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    get_settings.cache_clear()
    try:
        assert get_settings() is get_settings()
    finally:
        get_settings.cache_clear()
