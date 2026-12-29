from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Project, ProjectMember
from app.interfaces.repositories.project_repository import ProjectRepositoryProtocol
from app.models.project import ProjectMemberRecord, ProjectRecord, ProjectRole
from app.models.sentinel import UNSET, UnsetType
from app.repositories.cursor import decode_cursor, encode_cursor
from app.repositories.postgres.errors import translate_integrity_error
from app.repositories.postgres.mappers import member_to_record, project_to_record

from typing import NoReturn


class PostgresProjectRepository(ProjectRepositoryProtocol):
    """PostgreSQL persistence for projects and project memberships."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @staticmethod
    def _aware(value: datetime, field_name: str) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{field_name} must be timezone-aware.")
        return value

    @staticmethod
    def _raise_translated_integrity(exc: IntegrityError) -> NoReturn:
        translated = translate_integrity_error(exc)
        if translated is not None:
            raise translated from exc
        raise exc

    async def create_project(
        self,
        name: str,
        owner_id: UUID,
        description: str | None = None,
        created_at: datetime | None = None,
    ) -> ProjectRecord:
        timestamp = (
            self._aware(created_at, "created_at")
            if created_at
            else datetime.now(timezone.utc)
        )
        project = Project(
            id=uuid4(),
            name=name,
            owner_id=owner_id,
            description=description,
            created_at=timestamp,
            updated_at=timestamp,
        )
        member = ProjectMember(
            project_id=project.id,
            user_id=owner_id,
            role=ProjectRole.OWNER.value,
            joined_at=timestamp,
        )
        try:
            await self.session.flush()
            async with self.session.begin_nested():
                self.session.add_all([project, member])
                await self.session.flush()
        except IntegrityError as exc:
            self._raise_translated_integrity(exc)
        return project_to_record(project)

    async def get_project(self, project_id: UUID) -> ProjectRecord | None:
        row = await self.session.scalar(
            select(Project).where(
                Project.id == project_id, Project.deleted_at.is_(None)
            )
        )
        return project_to_record(row) if row else None

    async def list_projects_for_user(
        self,
        user_id: UUID,
        *,
        cursor: str | None = None,
        limit: int = 50,
    ) -> tuple[list[tuple[ProjectRecord, ProjectRole]], str | None]:
        if not 1 <= limit <= 100:
            raise ValueError("Project limit must be between 1 and 100.")
        query = (
            select(Project, ProjectMember.role)
            .join(ProjectMember, ProjectMember.project_id == Project.id)
            .where(ProjectMember.user_id == user_id, Project.deleted_at.is_(None))
        )
        if cursor is not None:
            cursor_ts, cursor_id = decode_cursor(cursor)
            query = query.where(
                or_(
                    Project.created_at > cursor_ts,
                    and_(Project.created_at == cursor_ts, Project.id > cursor_id),
                )
            )
        rows = (
            await self.session.execute(
                query.order_by(Project.created_at, Project.id).limit(limit + 1)
            )
        ).all()
        has_more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = (
            encode_cursor(rows[-1][0].created_at, rows[-1][0].id) if has_more else None
        )
        return (
            [(project_to_record(project), ProjectRole(role)) for project, role in rows],
            next_cursor,
        )

    async def update_project(
        self,
        project_id: UUID,
        name: str | None = None,
        description: str | None | UnsetType = UNSET,
        updated_at: datetime | None = None,
    ) -> ProjectRecord | None:
        row = await self.session.scalar(
            select(Project).where(
                Project.id == project_id, Project.deleted_at.is_(None)
            )
        )
        if row is None:
            return None
        changed = False
        if name is not None and name != row.name:
            row.name = name
            changed = True
        if not isinstance(description, UnsetType) and description != row.description:
            row.description = description
            changed = True
        if changed:
            row.updated_at = (
                self._aware(updated_at, "updated_at")
                if updated_at
                else datetime.now(timezone.utc)
            )
        if changed:
            await self.session.flush()
        return project_to_record(row)

    async def delete_project(self, project_id: UUID) -> bool:
        """Soft-delete a project by setting deleted_at."""
        row = await self.session.scalar(
            select(Project).where(
                Project.id == project_id, Project.deleted_at.is_(None)
            )
        )
        if row is None:
            return False
        now = max(datetime.now(timezone.utc), row.created_at)
        row.deleted_at = now
        row.updated_at = now
        await self.session.flush()
        return True

    async def get_member(
        self, project_id: UUID, user_id: UUID
    ) -> ProjectMemberRecord | None:
        row = await self.session.scalar(
            select(ProjectMember)
            .join(Project, Project.id == ProjectMember.project_id)
            .where(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == user_id,
                Project.deleted_at.is_(None),
            )
        )
        return member_to_record(row) if row else None

    async def add_member(
        self,
        project_id: UUID,
        user_id: UUID,
        role: ProjectRole,
        joined_at: datetime | None = None,
    ) -> ProjectMemberRecord:
        timestamp = (
            self._aware(joined_at, "joined_at")
            if joined_at
            else datetime.now(timezone.utc)
        )
        row = ProjectMember(
            project_id=project_id, user_id=user_id, role=role.value, joined_at=timestamp
        )
        try:
            await self.session.flush()
            async with self.session.begin_nested():
                self.session.add(row)
                await self.session.flush()
        except IntegrityError as exc:
            self._raise_translated_integrity(exc)
        return member_to_record(row)

    async def list_members(
        self,
        project_id: UUID,
        *,
        cursor: str | None = None,
        limit: int = 50,
    ) -> tuple[list[ProjectMemberRecord], str | None]:
        if not 1 <= limit <= 100:
            raise ValueError("Member limit must be between 1 and 100.")
        query = (
            select(ProjectMember)
            .join(Project, Project.id == ProjectMember.project_id)
            .where(ProjectMember.project_id == project_id, Project.deleted_at.is_(None))
        )
        if cursor is not None:
            cursor_ts, cursor_id = decode_cursor(cursor)
            query = query.where(
                or_(
                    ProjectMember.joined_at > cursor_ts,
                    and_(
                        ProjectMember.joined_at == cursor_ts,
                        ProjectMember.user_id > cursor_id,
                    ),
                )
            )
        rows = (
            await self.session.scalars(
                query.order_by(ProjectMember.joined_at, ProjectMember.user_id).limit(
                    limit + 1
                )
            )
        ).all()
        has_more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = (
            encode_cursor(rows[-1].joined_at, rows[-1].user_id) if has_more else None
        )
        return [member_to_record(row) for row in rows], next_cursor

    async def remove_member(self, project_id: UUID, user_id: UUID) -> bool:
        row = await self.session.scalar(
            select(ProjectMember)
            .join(Project, Project.id == ProjectMember.project_id)
            .where(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == user_id,
                Project.deleted_at.is_(None),
            )
        )
        if row is None:
            return False
        await self.session.delete(row)
        await self.session.flush()
        return True
