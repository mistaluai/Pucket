from app.core.config import Settings, get_settings
from app.models.constants import MAX_REQUEST_BODY_BYTES


def test_settings_defaults(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for var in (
        "APP_NAME",
        "ENVIRONMENT",
        "DEBUG",
        "CORS_ORIGINS",
        "MAX_REQUEST_BODY_BYTES",
    ):
        monkeypatch.delenv(var, raising=False)

    settings = Settings()

    assert settings.app_name == "Pucket"
    assert settings.environment == "development"
    assert settings.debug is False
    assert settings.cors_origins == ["*"]
    assert settings.max_request_body_bytes == MAX_REQUEST_BODY_BYTES


def test_settings_reads_env_and_dotenv(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text(
        "\n".join(
            [
                "APP_NAME=Pucket Staging",
                "ENVIRONMENT=staging",
                "DEBUG=true",
                "CORS_ORIGINS=http://localhost:3000, https://app.example.com",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APP_NAME", "Pucket Override")

    settings = Settings()

    assert settings.app_name == "Pucket Override"
    assert settings.environment == "staging"
    assert settings.debug is True
    assert settings.cors_origins == [
        "http://localhost:3000",
        "https://app.example.com",
    ]


def test_settings_blank_cors_origins_falls_back_to_wildcard(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CORS_ORIGINS", " , ")

    settings = Settings()

    assert settings.cors_origins == ["*"]


def test_get_settings_is_cached(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    get_settings.cache_clear()
    try:
        assert get_settings() is get_settings()
    finally:
        get_settings.cache_clear()
