from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from uuid import UUID
from app.models.constants import ActorType


@dataclass(frozen=True)
class PromptRecord:
    """Storage-independent representation of a prompt belonging to a project."""

    id: UUID
    project_id: UUID
    name: str
    archived: bool
    latest_version: int
    created_at: datetime
    updated_at: datetime
    archived_at: Optional[datetime] = None


@dataclass(frozen=True)
class PromptVersionRecord:
    """Immutable snapshot of a single prompt version."""

    id: UUID
    prompt_id: UUID
    project_id: UUID
    prompt_name: str
    version_number: int
    template: str
    config: Dict[str, Any] = field(default_factory=dict)
    change_summary: Optional[str] = None
    created_by: Optional[UUID] = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    created_by_type: Optional[ActorType] = None

    def __post_init__(self) -> None:
        if (self.created_by is None) != (self.created_by_type is None):
            raise ValueError(
                "created_by and created_by_type must both be set or both be None."
            )
