from datetime import datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field, field_validator

from app.models.constants import MAX_CONFIG_BYTES, MAX_TEMPLATE_LENGTH
from app.schemas.hygiene import reject_nul_bytes, validate_json_value
from app.models.constants import ActorType
from uuid import UUID


class CreatePromptVersionRequest(BaseModel):
    template: str = Field(
        ...,
        min_length=1,
        max_length=MAX_TEMPLATE_LENGTH,
        examples=["Review this diff: {{diff}}"],
    )

    config: Dict[str, Any] = Field(
        default_factory=dict,
        description="Model configuration for this prompt version",
    )

    change_summary: Optional[str] = Field(
        None,
        max_length=500,
        description="Description of changes in this version",
    )

    @field_validator("template")
    @classmethod
    def reject_blank_template(cls, value: str) -> str:
        reject_nul_bytes(value, "Prompt template")
        if not value.strip():
            raise ValueError("Prompt template cannot be blank")
        return value

    @field_validator("config")
    @classmethod
    def validate_config(cls, value: Dict[str, Any]) -> Dict[str, Any]:
        return validate_json_value(
            value, field_name="Prompt config", max_bytes=MAX_CONFIG_BYTES
        )

    @field_validator("change_summary")
    @classmethod
    def validate_change_summary(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return reject_nul_bytes(value, "Change summary")


class PromptVersionResponse(BaseModel):
    id: UUID
    prompt_name: str
    version_number: int
    template: str
    created_at: datetime
    config: Dict[str, Any] = Field(default_factory=dict)
    change_summary: Optional[str] = None
    created_by: Optional[UUID] = None
    created_by_type: Optional[ActorType] = None


class PromptVersionSummary(BaseModel):
    id: UUID
    version_number: int
    change_summary: Optional[str] = None
    created_by: Optional[UUID] = None
    created_at: datetime
    created_by_type: Optional[ActorType] = None
