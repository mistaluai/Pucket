from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional
from uuid import UUID


class ProjectRole(str, Enum):
    OWNER = "owner"
    COLLABORATOR = "collaborator"


ROLE_RANK: dict[ProjectRole, int] = {
    ProjectRole.COLLABORATOR: 1,
    ProjectRole.OWNER: 2,
}


@dataclass(frozen=True)
class ProjectRecord:
    """Storage-independent representation of a Pucket project."""

    id: UUID
    name: str
    description: Optional[str]
    owner_id: UUID
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class ProjectMemberRecord:
    """Storage-independent representation of a user's membership and role in a project."""

    project_id: UUID
    user_id: UUID
    role: ProjectRole
    joined_at: datetime
