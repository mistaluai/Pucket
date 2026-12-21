from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field
from uuid import UUID
from app.models.constants import ActorType


class ComparedVersionInfo(BaseModel):
    ref: str = Field(..., description="Original reference passed by the caller")
    resolved_by: Literal["version", "label", "latest"]
    version_number: int
    template: str
    config: Dict[str, Any] = Field(default_factory=dict)
    change_summary: Optional[str] = None
    created_by: Optional[UUID] = None
    created_at: datetime
    created_by_type: Optional[ActorType] = None


class TemplateDiffLine(BaseModel):
    type: Literal["unchanged", "added", "removed"]
    content: str
    base_line: Optional[int] = None
    target_line: Optional[int] = None


class TemplateDiff(BaseModel):
    has_changes: bool
    whitespace_only_changes: bool = False
    unified_diff: str
    lines: List[TemplateDiffLine]
    added_lines: int
    removed_lines: int
    unchanged_lines: int


class ConfigFieldChange(BaseModel):
    base: Any
    target: Any


class ConfigDiff(BaseModel):
    has_changes: bool
    added: Dict[str, Any] = Field(default_factory=dict)
    removed: Dict[str, Any] = Field(default_factory=dict)
    changed: Dict[str, ConfigFieldChange] = Field(default_factory=dict)


class PromptComparisonResponse(BaseModel):
    project_id: UUID
    prompt_name: str
    has_changes: bool
    base: ComparedVersionInfo
    target: ComparedVersionInfo
    template_diff: TemplateDiff
    config_diff: ConfigDiff
