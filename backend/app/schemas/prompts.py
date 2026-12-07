from typing import Dict, List
from pydantic import BaseModel, Field


SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"


class CreatePromptRequest(BaseModel):
    name: str = Field(
        ...,
        min_length=1,
        max_length=100,
        pattern=SLUG_PATTERN,
        examples=["code-reviewer"],
    )
    template: str = Field(..., min_length=1, examples=["Review this diff: {{diff}}"])
    config: Dict = Field(default_factory=dict)
    labels: List[str] = Field(default_factory=list)