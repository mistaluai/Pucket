from typing import Dict, List
from pydantic import BaseModel, Field


class CreatePromptRequest(BaseModel):
    name: str = Field(..., examples=["code-reviewer"])
    template: str = Field(..., min_length=1, examples=["Review this diff: {{diff}}"])
    config: Dict = Field(default_factory=dict)
    labels: List[str] = Field(default_factory=list)