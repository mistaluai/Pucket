from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any, NoReturn
from uuid import UUID, uuid4

from sqlalchemy import func, literal_column, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Prompt, PromptLabel, PromptVersion
from app.interfaces.repositories.prompt_repository import PromptRepositoryProtocol
from app.models.constants import ActorType
from app.models.prompt import PromptRecord, PromptVersionRecord
from app.repositories.postgres.errors import translate_integrity_error
from app.repositories.postgres.mappers import prompt_to_record, prompt_version_to_record

import copy


class PostgresPromptRepository(PromptRepositoryProtocol):
    """PostgreSQL persistence for prompts, immutable versions, and labels."""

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

    async def _prompt(
        self, project_id: UUID, name: str, *, lock: bool = False
    ) -> Prompt | None:
        query = select(Prompt).where(
            Prompt.project_id == project_id,
            Prompt.name == name,
            Prompt.deleted_at.is_(None),
        )
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        return await self.session.scalar(query)

    async def create_prompt(
        self,
        project_id: UUID,
        name: str,
        created_at: datetime | None = None,
        archived: bool = False,
        archived_at: datetime | None = None,
    ) -> PromptRecord:
        timestamp = (
            self._aware(created_at, "created_at")
            if created_at is not None
            else datetime.now(timezone.utc)
        )
        normalized_archived_at = (
            self._aware(archived_at, "archived_at") if archived_at is not None else None
        )
        row = Prompt(
            id=uuid4(),
            project_id=project_id,
            name=name,
            archived=archived,
            archived_at=normalized_archived_at,
            created_at=timestamp,
            updated_at=normalized_archived_at or timestamp,
        )
        try:
            await self.session.flush()
            async with self.session.begin_nested():
                self.session.add(row)
                await self.session.flush()
        except IntegrityError as exc:
            self._raise_translated_integrity(exc)

        return prompt_to_record(row)

    async def get_prompt(
        self,
        project_id: UUID,
        prompt_name: str,
        *,
        for_update: bool = False,
    ) -> PromptRecord | None:
        row = await self._prompt(project_id, prompt_name, lock=for_update)
        return prompt_to_record(row) if row else None

    async def list_prompts(
        self,
        project_id: UUID,
        page: int = 1,
        page_size: int = 10,
        include_archived: bool = False,
    ) -> tuple[list[PromptRecord], int]:
        if page < 1 or page_size < 1:
            raise ValueError("page and page_size must be positive.")

        query = select(Prompt).where(
            Prompt.project_id == project_id,
            Prompt.deleted_at.is_(None),
        )
        if not include_archived:
            query = query.where(Prompt.archived.is_(False))

        total = await self.session.scalar(
            select(func.count()).select_from(query.subquery())
        )
        rows = (
            await self.session.scalars(
                query.order_by(Prompt.created_at.desc(), Prompt.name)
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        return [prompt_to_record(row) for row in rows], total or 0

    async def archive_prompt(
        self,
        project_id: UUID,
        prompt_name: str,
        archived_at: datetime | None = None,
    ) -> PromptRecord | None:
        row = await self._prompt(project_id, prompt_name)
        if row is None:
            return None

        if not row.archived:
            timestamp = (
                self._aware(archived_at, "archived_at")
                if archived_at is not None
                else datetime.now(timezone.utc)
            )
            row.archived = True
            row.archived_at = timestamp
            row.updated_at = timestamp
            await self.session.flush()
        return prompt_to_record(row)

    async def restore_prompt(
        self,
        project_id: UUID,
        prompt_name: str,
        updated_at: datetime | None = None,
    ) -> PromptRecord | None:
        row = await self._prompt(project_id, prompt_name, lock=True)
        if row is None:
            return None

        if row.archived:
            timestamp = (
                self._aware(updated_at, "updated_at")
                if updated_at is not None
                else datetime.now(timezone.utc)
            )
            row.archived = False
            row.archived_at = None
            row.updated_at = timestamp
            await self.session.flush()
        return prompt_to_record(row)

    async def _version_row(
        self,
        project_id: UUID,
        prompt_name: str,
        *,
        version_number: int | None = None,
        version_id: UUID | None = None,
    ) -> tuple[PromptVersion, str] | None:
        if (version_number is None) == (version_id is None):
            raise ValueError(
                "Exactly one of version_number or version_id must be provided."
            )

        query = (
            select(PromptVersion, Prompt.name)
            .join(Prompt, Prompt.id == PromptVersion.prompt_id)
            .where(
                PromptVersion.project_id == project_id,
                Prompt.deleted_at.is_(None),
            )
        )
        if version_number is not None:
            query = query.where(
                Prompt.name == prompt_name,
                PromptVersion.version_number == version_number,
            )
        else:
            query = query.where(PromptVersion.id == version_id)
        row = (await self.session.execute(query)).first()
        return (row[0], row[1]) if row is not None else None

    async def create_prompt_version(
        self,
        project_id: UUID,
        prompt_name: str,
        template: str,
        config: dict[str, Any] | None = None,
        change_summary: str | None = None,
        created_by: UUID | None = None,
        created_by_type: ActorType | None = None,
        created_at: datetime | None = None,
        version_id: UUID | None = None,
    ) -> PromptVersionRecord:
        prompt = await self._prompt(project_id, prompt_name, lock=True)
        if prompt is None:
            raise KeyError(
                f"Prompt '{prompt_name}' not found in project '{project_id}'."
            )
        if prompt.archived:
            raise ValueError(f"Cannot add versions to archived prompt '{prompt_name}'.")
        if (created_by is None) != (created_by_type is None):
            raise ValueError(
                "created_by and created_by_type must both be set or both be None."
            )

        timestamp = (
            self._aware(created_at, "created_at")
            if created_at is not None
            else datetime.now(timezone.utc)
        )
        version_number = prompt.latest_version + 1
        row = PromptVersion(
            id=version_id or uuid4(),
            prompt_id=prompt.id,
            project_id=project_id,
            version_number=version_number,
            template=template,
            config=copy.deepcopy(config) if config is not None else {},
            change_summary=change_summary,
            created_by=created_by,
            created_by_type=created_by_type,
            created_at=timestamp,
        )

        try:
            await self.session.flush()
            # Keep the counter update and immutable insert in the same savepoint.
            async with self.session.begin_nested():
                prompt.latest_version = version_number
                prompt.updated_at = timestamp
                self.session.add(row)
                await self.session.flush()
        except IntegrityError as exc:
            self._raise_translated_integrity(exc)
        return prompt_version_to_record(row, prompt.name)

    async def get_prompt_version(
        self, project_id: UUID, prompt_name: str, version_number: int
    ) -> PromptVersionRecord | None:
        pair = await self._version_row(
            project_id, prompt_name, version_number=version_number
        )
        return prompt_version_to_record(*pair) if pair else None

    async def get_prompt_version_by_id(
        self, project_id: UUID, version_id: UUID
    ) -> PromptVersionRecord | None:
        pair = await self._version_row(project_id, "", version_id=version_id)
        return prompt_version_to_record(*pair) if pair else None

    async def get_latest_prompt_version(
        self, project_id: UUID, prompt_name: str
    ) -> PromptVersionRecord | None:
        prompt = await self._prompt(project_id, prompt_name)
        if prompt is None or prompt.latest_version == 0:
            return None
        return await self.get_prompt_version(
            project_id, prompt_name, prompt.latest_version
        )

    async def list_prompt_versions(
        self,
        project_id: UUID,
        prompt_name: str,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[PromptVersionRecord], int]:
        if page < 1 or page_size < 1:
            raise ValueError("page and page_size must be positive.")

        prompt = await self._prompt(project_id, prompt_name)
        if prompt is None:
            return [], 0

        query = select(PromptVersion).where(PromptVersion.prompt_id == prompt.id)
        total = await self.session.scalar(
            select(func.count()).select_from(query.subquery())
        )
        rows = (
            await self.session.scalars(
                query.order_by(PromptVersion.version_number.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        return [prompt_version_to_record(row, prompt.name) for row in rows], total or 0

    async def upsert_label(
        self,
        project_id: UUID,
        prompt_name: str,
        label_value: str,
        version_number: int,
    ) -> bool:
        prompt = await self._prompt(project_id, prompt_name)
        if prompt is None:
            raise KeyError(
                f"Prompt '{prompt_name}' not found in project '{project_id}'."
            )

        version_exists = await self.session.scalar(
            select(PromptVersion.id).where(
                PromptVersion.prompt_id == prompt.id,
                PromptVersion.version_number == version_number,
            )
        )
        if version_exists is None:
            raise KeyError(f"Prompt version {version_number} not found.")

        timestamp = datetime.now(timezone.utc)
        statement = pg_insert(PromptLabel).values(
            prompt_id=prompt.id,
            label_value=label_value,
            version_number=version_number,
            updated_at=timestamp,
        )
        statement = statement.on_conflict_do_update(
            index_elements=[PromptLabel.prompt_id, PromptLabel.label_value],
            set_={
                "version_number": statement.excluded.version_number,
                "updated_at": statement.excluded.updated_at,
            },
        ).returning(literal_column("(xmax = 0)").label("created"))

        try:
            await self.session.flush()
            async with self.session.begin_nested():
                created = bool((await self.session.execute(statement)).scalar_one())
        except IntegrityError as exc:
            self._raise_translated_integrity(exc)
        return created

    async def get_label_version(
        self, project_id: UUID, prompt_name: str, label_value: str
    ) -> int | None:
        prompt = await self._prompt(project_id, prompt_name)
        if prompt is None:
            return None
        row = await self.session.get(PromptLabel, (prompt.id, label_value))
        return row.version_number if row else None

    async def get_labels_for_prompt(
        self, project_id: UUID, prompt_name: str
    ) -> dict[str, int]:
        prompt = await self._prompt(project_id, prompt_name)
        if prompt is None:
            return {}
        rows = (
            await self.session.scalars(
                select(PromptLabel)
                .where(PromptLabel.prompt_id == prompt.id)
                .order_by(PromptLabel.label_value)
            )
        ).all()
        return {row.label_value: row.version_number for row in rows}

    async def get_labels_for_prompts(
        self, project_id: UUID, prompt_ids: Sequence[UUID]
    ) -> dict[UUID, dict[str, int]]:
        if not prompt_ids:
            return {}

        allowed = select(Prompt.id).where(
            Prompt.id.in_(prompt_ids),
            Prompt.project_id == project_id,
            Prompt.deleted_at.is_(None),
        )
        rows = (
            await self.session.scalars(
                select(PromptLabel)
                .where(PromptLabel.prompt_id.in_(allowed))
                .order_by(PromptLabel.prompt_id, PromptLabel.label_value)
            )
        ).all()
        result: dict[UUID, dict[str, int]] = {}
        for row in rows:
            result.setdefault(row.prompt_id, {})[row.label_value] = row.version_number
        return result

    async def delete_label(
        self, project_id: UUID, prompt_name: str, label_value: str
    ) -> bool:
        prompt = await self._prompt(project_id, prompt_name)
        if prompt is None:
            return False

        row = await self.session.get(PromptLabel, (prompt.id, label_value))
        if row is None:
            return False
        await self.session.delete(row)
        await self.session.flush()
        return True
