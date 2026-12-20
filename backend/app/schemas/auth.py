import re
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator
from models.constants import (
    EMAIL_PATTERN,
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
)

_EMAIL_RE = re.compile(EMAIL_PATTERN)


def validate_email_address(value: str) -> str:
    cleaned = value.strip().casefold()
    if not _EMAIL_RE.fullmatch(cleaned):
        raise ValueError("Invalid email address")
    return cleaned


class RegisterRequest(BaseModel):
    email: str
    password: str = Field(
        ..., min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH
    )
    full_name: str | None = None

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return validate_email_address(value)

    @field_validator("full_name")
    @classmethod
    def normalize_full_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class LoginRequest(BaseModel):
    email: str
    password: str = Field(..., max_length=MAX_PASSWORD_LENGTH)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return validate_email_address(value)


class UserResponse(BaseModel):
    id: UUID
    email: str
    full_name: str | None
    created_at: datetime


class UserRecord(BaseModel):
    """Internal user data shared by authentication and authorization code."""

    id: UUID
    email: str
    password_hash: str
    full_name: str | None
    created_at: datetime
    is_active: bool = True


class SessionRecord(BaseModel):
    """Internal representation of an issued access-token session."""

    id: UUID
    user_id: UUID
    token_hash: str
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None


class TokenResponse(BaseModel):
    token_type: str = "bearer"
    access_token: str
