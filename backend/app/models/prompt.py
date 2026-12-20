from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Optional


@dataclass(frozen=True)
class PromptRecord:
    """Storage-independent representation of a prompt belonging to a project."""

    id: str
    project_id: str
    name: str
    archived: bool
    latest_version: int
    created_at: datetime
    updated_at: datetime
    archived_at: Optional[datetime] = None


@dataclass(frozen=True)
class PromptVersionRecord:
    """Immutable snapshot of a single prompt version."""

    id: str
    prompt_id: str
    project_id: str
    prompt_name: str
    version_number: int
    template: str
    config: Dict[str, Any] = field(default_factory=dict)
    change_summary: Optional[str] = None
    created_by: Optional[str] = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
