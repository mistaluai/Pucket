from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.models.constants import MAX_API_KEY_NAME_LENGTH
from app.schemas.hygiene import reject_nul_bytes


class CreateApiKeyRequest(BaseModel):
    name: str = Field(
        ...,
        min_length=1,
        max_length=MAX_API_KEY_NAME_LENGTH,
        examples=["production-sdk"],
    )

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        reject_nul_bytes(value, "API key name")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("API key name cannot be blank")
        return cleaned


class ApiKeyResponse(BaseModel):
    id: UUID
    project_id: UUID
    name: str
    key_prefix: str
    created_by: Optional[UUID] = None
    created_at: datetime
    last_used_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None


class CreateApiKeyResponse(ApiKeyResponse):
    raw_key: str = Field(
        ...,
        description="Plaintext API key returned once upon creation; store it securely.",
    )


class RevokeApiKeyResponse(BaseModel):
    status: Literal["revoked"] = "revoked"
    project_id: UUID
    api_key_id: UUID
    revoked_at: datetime
