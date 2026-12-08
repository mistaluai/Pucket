
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field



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


class PromptVersionResponse(BaseModel):
    id: str
    prompt_name: str
    version_number: int
    template: str
    config: Dict[str, Any] = Field(default_factory=dict)
    change_summary: Optional[str] = None
    created_by: Optional[str] = None
    created_at: datetime


class PromptVersionSummary(BaseModel):
    id: str
    version_number: int
    change_summary: Optional[str] = None
    created_by: Optional[str] = None
    created_at: datetime


class PaginationResponse(BaseModel):
    page: int
    page_size: int
    total_items: int
    total_pages: int


class PromptVersionListResponse(BaseModel):
    items: List[PromptVersionSummary]
    pagination: PaginationResponse