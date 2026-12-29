import copy
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from app.interfaces.repositories.errors import DuplicateEntityError
from app.models.project import ProjectMemberRecord, ProjectRecord, ProjectRole
from app.models.sentinel import UNSET, UnsetType
from app.repositories.cursor import decode_cursor, encode_cursor
from app.repositories.mock.auth_mock_repository import SEED_COLLAB_ID, SEED_OWNER_ID

SEED_PROJECT_ID = UUID("55555555-5555-5555-5555-555555555555")


class DuplicateMemberError(DuplicateEntityError):
    """Raised when a user is already a member of the project."""


class MockProjectRepository:
    """Shared in-memory async mock repository for projects and RBAC memberships."""

    def __init__(self) -> None:
        self._projects: dict[UUID, ProjectRecord] = {}
        self._members: dict[tuple[UUID, UUID], ProjectMemberRecord] = {}
        self._seed_data()

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def _copy_project(record: ProjectRecord) -> ProjectRecord:
        return ProjectRecord(
            id=record.id,
            name=record.name,
            description=record.description,
            owner_id=record.owner_id,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    @staticmethod
    def _copy_member(record: ProjectMemberRecord) -> ProjectMemberRecord:
        return ProjectMemberRecord(
            project_id=record.project_id,
            user_id=record.user_id,
            role=record.role,
            joined_at=record.joined_at,
        )

    def reset(self) -> None:
        """Restore the repository to its initial seeded state."""
        self._projects.clear()
        self._members.clear()
        self._seed_data()

    def snapshot_state(self) -> dict[str, Any]:
        return copy.deepcopy(
            {
                "projects": self._projects,
                "members": self._members,
            }
        )

    def restore_state(self, snapshot: dict[str, Any]) -> None:
        restored = copy.deepcopy(snapshot)
        self._projects = restored["projects"]
        self._members = restored["members"]

    def _seed_data(self) -> None:
        """Seed default project aligned with MockPromptRepository."""
        created_at = datetime(2026, 12, 1, tzinfo=timezone.utc)
        project = ProjectRecord(
            id=SEED_PROJECT_ID,
            name="Pucket Core",
            description="Default seeded project",
            owner_id=SEED_OWNER_ID,
            created_at=created_at,
            updated_at=created_at,
        )
        self._projects[project.id] = project
        self._members[(project.id, SEED_OWNER_ID)] = ProjectMemberRecord(
            project_id=project.id,
            user_id=SEED_OWNER_ID,
            role=ProjectRole.OWNER,
            joined_at=created_at,
        )
        self._members[(project.id, SEED_COLLAB_ID)] = ProjectMemberRecord(
            project_id=project.id,
            user_id=SEED_COLLAB_ID,
            role=ProjectRole.COLLABORATOR,
            joined_at=created_at,
        )

    async def create_project(
        self,
        name: str,
        owner_id: UUID,
        description: str | None = None,
        created_at: datetime | None = None,
    ) -> ProjectRecord:
        """Create a new project and assign its creator as OWNER."""
        now = created_at or self._now()
        project_id = uuid4()
        record = ProjectRecord(
            id=project_id,
            name=name,
            description=description,
            owner_id=owner_id,
            created_at=now,
            updated_at=now,
        )
        self._projects[project_id] = record
        self._members[(project_id, owner_id)] = ProjectMemberRecord(
            project_id=project_id,
            user_id=owner_id,
            role=ProjectRole.OWNER,
            joined_at=now,
        )
        return self._copy_project(record)

    async def get_project(self, project_id: UUID) -> ProjectRecord | None:
        """Retrieve a project by ID."""
        record = self._projects.get(project_id)
        return self._copy_project(record) if record else None

    async def list_projects_for_user(
        self,
        user_id: UUID,
        *,
        cursor: str | None = None,
        limit: int = 50,
    ) -> tuple[list[tuple[ProjectRecord, ProjectRole]], str | None]:
        """Return paginated projects where the user is a member alongside their role."""
        if not 1 <= limit <= 100:
            raise ValueError("Project limit must be between 1 and 100.")
        results: list[tuple[ProjectRecord, ProjectRole]] = []
        for (pid, uid), member in self._members.items():
            if uid == user_id and pid in self._projects:
                results.append((self._copy_project(self._projects[pid]), member.role))
        results.sort(key=lambda item: (item[0].created_at, item[0].id))
        if cursor is not None:
            cursor_ts, cursor_id = decode_cursor(cursor)
            results = [
                item
                for item in results
                if (item[0].created_at, item[0].id) > (cursor_ts, cursor_id)
            ]
        has_more = len(results) > limit
        page = results[:limit]
        next_cursor = (
            encode_cursor(page[-1][0].created_at, page[-1][0].id) if has_more else None
        )
        return page, next_cursor

    async def update_project(
        self,
        project_id: UUID,
        name: str | None = None,
        description: str | None | UnsetType = UNSET,
        updated_at: datetime | None = None,
    ) -> ProjectRecord | None:
        """Update mutable fields of an existing project."""
        record = self._projects.get(project_id)
        if record is None:
            return None

        new_name = record.name
        new_description = record.description
        changed = False
        if name is not None and name != record.name:
            new_name = name
            changed = True
        if not isinstance(description, UnsetType) and description != record.description:
            new_description = description
            changed = True
        if changed:
            record = replace(
                record,
                name=new_name,
                description=new_description,
                updated_at=updated_at or self._now(),
            )
            self._projects[project_id] = record
        return self._copy_project(record)

    async def delete_project(self, project_id: UUID) -> bool:
        """Delete a project and all its membership records."""
        if project_id not in self._projects:
            return False

        del self._projects[project_id]
        keys_to_remove = [key for key in self._members if key[0] == project_id]
        for key in keys_to_remove:
            del self._members[key]
        return True

    async def get_member(
        self, project_id: UUID, user_id: UUID
    ) -> ProjectMemberRecord | None:
        """Retrieve a specific member record in a project."""
        member = self._members.get((project_id, user_id))
        return self._copy_member(member) if member else None

    async def add_member(
        self,
        project_id: UUID,
        user_id: UUID,
        role: ProjectRole,
        joined_at: datetime | None = None,
    ) -> ProjectMemberRecord:
        """Add a user as a member of a project."""
        key = (project_id, user_id)
        if key in self._members:
            raise DuplicateMemberError(
                "User is already a member of this project.",
                entity="project_member",
                field="user_id",
                value=str(user_id),
                constraint="uq_project_members_project_id_user_id",
            )
        member = ProjectMemberRecord(
            project_id=project_id,
            user_id=user_id,
            role=role,
            joined_at=joined_at or self._now(),
        )
        self._members[key] = member
        return self._copy_member(member)

    async def list_members(
        self,
        project_id: UUID,
        *,
        cursor: str | None = None,
        limit: int = 50,
    ) -> tuple[list[ProjectMemberRecord], str | None]:
        """Return paginated members belonging to a project."""
        if not 1 <= limit <= 100:
            raise ValueError("Member limit must be between 1 and 100.")
        members = [
            self._copy_member(member)
            for (pid, _), member in self._members.items()
            if pid == project_id
        ]
        members.sort(key=lambda m: (m.joined_at, m.user_id))
        if cursor is not None:
            cursor_ts, cursor_id = decode_cursor(cursor)
            members = [
                member
                for member in members
                if (member.joined_at, member.user_id) > (cursor_ts, cursor_id)
            ]
        has_more = len(members) > limit
        page = members[:limit]
        next_cursor = (
            encode_cursor(page[-1].joined_at, page[-1].user_id) if has_more else None
        )
        return page, next_cursor

    async def remove_member(self, project_id: UUID, user_id: UUID) -> bool:
        """Remove a user from a project."""
        return self._members.pop((project_id, user_id), None) is not None
