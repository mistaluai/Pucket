from datetime import datetime
from typing import Annotated, Any, Dict, List

from fastapi import Path
from pydantic import AfterValidator, BaseModel, Field, PositiveInt, field_validator

SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
RESERVED_LABEL_NAMES = frozenset({"latest"})


def _reject_reserved_label_name(value: str) -> str:
    if value in RESERVED_LABEL_NAMES or (value.isascii() and value.isdigit()):
        raise ValueError(
            "Label name cannot be a reserved name ('latest') or numeric-only."
        )
    return value


LabelName = Annotated[
    str,
    Field(min_length=1, max_length=100, pattern=SLUG_PATTERN),
    AfterValidator(_reject_reserved_label_name),
]
SlugPath = Annotated[
    str,
    Path(..., min_length=1, max_length=100, pattern=SLUG_PATTERN),
]
LabelPath = Annotated[
    str,
    Path(..., min_length=1, max_length=100, pattern=SLUG_PATTERN),
    AfterValidator(_reject_reserved_label_name),
]


class CreatePromptRequest(BaseModel):
    name: str = Field(
        ...,
        min_length=1,
        max_length=100,
        pattern=SLUG_PATTERN,
        examples=["code-reviewer"],
    )
    template: str = Field(..., min_length=1, examples=["Review this diff: {{diff}}"])
    config: Dict[str, Any] = Field(default_factory=dict)
    labels: List[LabelName] = Field(default_factory=list)

    @field_validator("template")
    @classmethod
    def reject_blank_template(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Prompt template cannot be blank")
        return value


class PromptVersionSnapshot(BaseModel):
    version: PositiveInt
    template: str
    config: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class PromptResponse(BaseModel):
    project_id: str
    name: str
    archived: bool
    created_at: datetime
    updated_at: datetime
    labels: Dict[LabelName, PositiveInt] = Field(default_factory=dict)
    versions: List[PromptVersionSnapshot]


class PromptSummaryResponse(BaseModel):
    project_id: str
    name: str
    archived: bool
    latest_version: PositiveInt
    labels: Dict[LabelName, PositiveInt] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class ArchivePromptResponse(BaseModel):
    status: str
    project_id: str
    prompt_name: str
    archived_at: datetime
