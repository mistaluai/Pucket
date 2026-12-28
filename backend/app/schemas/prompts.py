from datetime import datetime
from typing import Annotated, Any, Dict, List

from pydantic import AfterValidator, BaseModel, Field, PositiveInt, field_validator

from app.models.constants import (
    MAX_CONFIG_BYTES,
    MAX_PROMPT_LABELS,
    MAX_TEMPLATE_LENGTH,
    RESERVED_LABEL_NAMES,
    SLUG_MAX_LENGTH,
    SLUG_PATTERN,
)
from app.schemas.hygiene import reject_nul_bytes, validate_json_value
from uuid import UUID


def reject_reserved_label_name(value: str) -> str:
    if value in RESERVED_LABEL_NAMES or (value.isascii() and value.isdigit()):
        raise ValueError(
            "Label name cannot be a reserved name ('latest') or numeric-only."
        )
    return value


LabelName = Annotated[
    str,
    Field(min_length=1, max_length=SLUG_MAX_LENGTH, pattern=SLUG_PATTERN),
    AfterValidator(reject_reserved_label_name),
]


class CreatePromptRequest(BaseModel):
    name: str = Field(
        ...,
        min_length=1,
        max_length=SLUG_MAX_LENGTH,
        pattern=SLUG_PATTERN,
        examples=["code-reviewer"],
    )
    template: str = Field(
        ...,
        min_length=1,
        max_length=MAX_TEMPLATE_LENGTH,
        examples=["Review this diff: {{diff}}"],
    )
    config: Dict[str, Any] = Field(default_factory=dict)
    labels: List[LabelName] = Field(default_factory=list, max_length=MAX_PROMPT_LABELS)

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


class PromptVersionSnapshot(BaseModel):
    version: PositiveInt
    template: str
    config: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class PromptResponse(BaseModel):
    project_id: UUID
    name: str
    archived: bool
    created_at: datetime
    updated_at: datetime
    labels: Dict[LabelName, PositiveInt] = Field(default_factory=dict)
    versions: List[PromptVersionSnapshot]


class PromptSummaryResponse(BaseModel):
    project_id: UUID
    name: str
    archived: bool
    latest_version: PositiveInt
    labels: Dict[LabelName, PositiveInt] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class ArchivePromptResponse(BaseModel):
    status: str
    project_id: UUID
    prompt_name: str
    archived_at: datetime
