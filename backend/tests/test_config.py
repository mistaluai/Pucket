from datetime import timedelta

from pydantic import ValidationError
import pytest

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
        "ACCESS_TOKEN_TTL_MINUTES",
        "PAYLOAD_RETENTION_DAYS",
    ):
        monkeypatch.delenv(var, raising=False)

    settings = Settings()

    assert settings.app_name == "Pucket"
    assert settings.environment == "development"
    assert settings.debug is False
    assert settings.cors_origins == ["*"]
    assert settings.max_request_body_bytes == MAX_REQUEST_BODY_BYTES
    assert settings.access_token_ttl_minutes == 30
    assert settings.payload_retention_days == 30
    assert settings.access_token_ttl == timedelta(minutes=30)
    assert settings.payload_retention == timedelta(days=30)


def test_settings_reads_env_and_dotenv(monkeypatch, tmp_path):
    for var in ("ACCESS_TOKEN_TTL_MINUTES", "PAYLOAD_RETENTION_DAYS"):
        monkeypatch.delenv(var, raising=False)
    (tmp_path / ".env").write_text(
        "\n".join(
            [
                "APP_NAME=Pucket Staging",
                "ENVIRONMENT=staging",
                "DEBUG=true",
                "CORS_ORIGINS=http://localhost:3000, https://app.example.com",
                "ACCESS_TOKEN_TTL_MINUTES=45",
                "PAYLOAD_RETENTION_DAYS=14",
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
    assert settings.access_token_ttl == timedelta(minutes=45)
    assert settings.payload_retention == timedelta(days=14)


@pytest.mark.parametrize(
    "env_var",
    ["ACCESS_TOKEN_TTL_MINUTES", "PAYLOAD_RETENTION_DAYS"],
)
def test_settings_rejects_non_positive_ttl_and_retention(
    monkeypatch, tmp_path, env_var
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ACCESS_TOKEN_TTL_MINUTES", raising=False)
    monkeypatch.delenv("PAYLOAD_RETENTION_DAYS", raising=False)
    monkeypatch.setenv(env_var, "0")

    with pytest.raises(ValidationError):
        Settings()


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
