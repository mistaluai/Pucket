from typing import Literal

from pydantic import BaseModel, Field, PositiveInt
from uuid import UUID


class AssignPromptLabelRequest(BaseModel):
    version_number: PositiveInt = Field(
        ...,
        description="Version number the label should point to",
        examples=[1, 2],
    )


class AssignPromptLabelResponse(BaseModel):
    status: Literal["assigned", "updated"]
    project_id: UUID
    prompt_name: str
    label_value: str
    version_number: PositiveInt


class DeletePromptLabelResponse(BaseModel):
    status: Literal["deleted"]
    project_id: UUID
    prompt_name: str
    label_value: str
