from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.models.project import ProjectMemberRecord, ProjectRecord, ProjectRole
from app.models.sentinel import UNSET, UnsetType


class ProjectRepositoryProtocol(Protocol):
    """Storage-agnostic async repository contract for projects and memberships."""

    async def create_project(
        self,
        name: str,
        owner_id: UUID,
        description: str | None = None,
        created_at: datetime | None = None,
    ) -> ProjectRecord:
        """Create a project and assign owner_id as OWNER atomically."""
        ...

    async def get_project(self, project_id: UUID) -> ProjectRecord | None:
        """Retrieve a project by UUID, or None if missing."""
        ...

    async def list_projects_for_user(
        self,
        user_id: UUID,
        *,
        cursor: str | None = None,
        limit: int = 50,
    ) -> tuple[list[tuple[ProjectRecord, ProjectRole]], str | None]:
        """Return paginated (project, role) pairs for user_id ordered by (created_at ASC, id ASC)."""
        ...

    async def update_project(
        self,
        project_id: UUID,
        name: str | None = None,
        description: str | None | UnsetType = UNSET,
        updated_at: datetime | None = None,
    ) -> ProjectRecord | None:
        """Update mutable project fields; no-op updates must preserve updated_at.

        Returns None if project_id does not exist.
        """
        ...

    async def delete_project(self, project_id: UUID) -> bool:
        """Delete a project and all its memberships.

        Returns True if the project existed and was deleted, False otherwise.
        """
        ...

    async def get_member(
        self, project_id: UUID, user_id: UUID
    ) -> ProjectMemberRecord | None:
        """Retrieve a user's membership record in project_id, or None."""
        ...

    async def add_member(
        self,
        project_id: UUID,
        user_id: UUID,
        role: ProjectRole,
        joined_at: datetime | None = None,
    ) -> ProjectMemberRecord:
        """Add a user to project_id with the given role.

        Raises DuplicateEntityError if (project_id, user_id) already exists.
        """
        ...

    async def list_members(
        self,
        project_id: UUID,
        *,
        cursor: str | None = None,
        limit: int = 50,
    ) -> tuple[list[ProjectMemberRecord], str | None]:
        """Return paginated memberships in project_id ordered by (joined_at ASC, user_id ASC)."""
        ...

    async def remove_member(self, project_id: UUID, user_id: UUID) -> bool:
        """Remove a user from project_id.

        Returns True if the membership existed and was removed, False otherwise.
        """
        ...
