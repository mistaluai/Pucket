from datetime import timedelta
from functools import lru_cache
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.models.constants import MAX_REQUEST_BODY_BYTES


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env files."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Pucket"
    environment: str = "development"
    debug: bool = False
    log_level: str = "INFO"
    database_url: str = "postgresql+psycopg_async://pucket:pucket@localhost:5432/pucket"

    cors_origins: Annotated[list[str], NoDecode] = ["*"]
    max_request_body_bytes: int = Field(default=MAX_REQUEST_BODY_BYTES, ge=1)
    access_token_ttl_minutes: int = Field(default=30, ge=1)
    payload_retention_days: int = Field(default=30, ge=1)

    @property
    def access_token_ttl(self) -> timedelta:
        return timedelta(minutes=self.access_token_ttl_minutes)

    @property
    def payload_retention(self) -> timedelta:
        return timedelta(days=self.payload_retention_days)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            origins = [item.strip() for item in value.split(",") if item.strip()]
            return origins or ["*"]
        return value


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
