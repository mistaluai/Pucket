from datetime import datetime
from typing import Annotated, Any, Dict, List

from fastapi import Path
from pydantic import BaseModel, Field, PositiveInt, field_validator

SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
LabelName = Annotated[str, Field(min_length=1, max_length=100, pattern=SLUG_PATTERN)]
SlugPath = Annotated[
    str,
    Path(..., min_length=1, max_length=100, pattern=SLUG_PATTERN),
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
