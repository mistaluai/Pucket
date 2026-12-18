from datetime import datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field, field_validator


class CreatePromptVersionRequest(BaseModel):
    template: str = Field(
        ...,
        min_length=1,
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
        if not value.strip():
            raise ValueError("Prompt template cannot be blank")
        return value


class PromptVersionResponse(BaseModel):
    id: str
    prompt_name: str
    version_number: int
    template: str
    created_at: datetime
    config: Dict[str, Any] = Field(default_factory=dict)
    change_summary: Optional[str] = None
    created_by: Optional[str] = None


class PromptVersionSummary(BaseModel):
    id: str
    version_number: int
    change_summary: Optional[str] = None
    created_by: Optional[str] = None
    created_at: datetime
