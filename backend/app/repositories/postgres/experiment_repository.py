from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Prompt, PromptExperiment, PromptExperimentVariant
from app.interfaces.repositories.experiment_repository import (
    ExperimentRepositoryProtocol,
)
from app.models.experiment import (
    FallbackType,
    PromptExperimentRecord,
    PromptExperimentVariantRecord,
)
from app.repositories.cursor import decode_cursor, encode_cursor
from app.repositories.postgres.errors import translate_integrity_error
from app.repositories.postgres.mappers import experiment_to_record, variant_to_record


class PostgresExperimentRepository(ExperimentRepositoryProtocol):
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @staticmethod
    def _aware(value: datetime, field_name: str) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{field_name} must be timezone-aware.")
        return value

    async def _query(
        self,
        project_id: UUID,
        experiment_id: UUID | None = None,
        *,
        lock: bool = False,
    ) -> tuple[PromptExperiment, str] | None:
        query = (
            select(PromptExperiment, Prompt.name)
            .join(Prompt, Prompt.id == PromptExperiment.prompt_id)
            .where(
                PromptExperiment.project_id == project_id,
                PromptExperiment.deleted_at.is_(None),
            )
            .order_by(PromptExperiment.created_at, PromptExperiment.id)
        )
        if experiment_id is not None:
            query = query.where(PromptExperiment.id == experiment_id)
        if lock:
            query = query.with_for_update(of=PromptExperiment).execution_options(
                populate_existing=True
            )
        row = (await self.session.execute(query)).first()
        return (row[0], row[1]) if row is not None else None

    async def _prompt_for_experiment(
        self, project_id: UUID, prompt_id: UUID, prompt_name: str
    ) -> Prompt | None:
        return await self.session.scalar(
            select(Prompt).where(
                Prompt.id == prompt_id,
                Prompt.project_id == project_id,
                Prompt.name == prompt_name,
                Prompt.deleted_at.is_(None),
            )
        )

    async def _flush_translated(
        self, row: PromptExperiment | PromptExperimentVariant
    ) -> None:
        """Flush a write inside a savepoint so the outer transaction survives."""
        await self.session.flush()
        try:
            async with self.session.begin_nested():
                self.session.add(row)
                await self.session.flush()
        except IntegrityError as exc:
            translated = translate_integrity_error(exc)
            if translated:
                raise translated from exc
            raise

    async def create_experiment(
        self,
        *,
        project_id: UUID,
        prompt_id: UUID,
        prompt_name: str,
        name: str,
        fallback_type: FallbackType,
        fallback_version_id: UUID | None = None,
        fallback_label: str | None = None,
        experiment_id: UUID | None = None,
        created_at: datetime | None = None,
    ) -> PromptExperimentRecord:
        prompt = await self._prompt_for_experiment(project_id, prompt_id, prompt_name)
        if prompt is None:
            raise KeyError(
                f"Prompt '{prompt_name}' not found in project '{project_id}'."
            )
        timestamp = (
            self._aware(created_at, "created_at")
            if created_at is not None
            else datetime.now(timezone.utc)
        )
        row = PromptExperiment(
            id=experiment_id or uuid4(),
            project_id=project_id,
            prompt_id=prompt_id,
            name=name,
            fallback_type=fallback_type,
            fallback_version_id=fallback_version_id,
            fallback_label=fallback_label,
            created_at=timestamp,
            updated_at=timestamp,
        )
        await self._flush_translated(row)
        return experiment_to_record(row, prompt.name)

    async def create_variant(
        self,
        *,
        project_id: UUID,
        experiment_id: UUID,
        prompt_version_id: UUID,
        version_number: int,
        key: str,
        traffic_weight: int,
        variant_id: UUID | None = None,
        created_at: datetime | None = None,
    ) -> PromptExperimentVariantRecord:
        experiment = await self.session.scalar(
            select(PromptExperiment).where(
                PromptExperiment.id == experiment_id,
                PromptExperiment.project_id == project_id,
                PromptExperiment.deleted_at.is_(None),
            )
        )
        if experiment is None:
            raise KeyError(
                f"Experiment '{experiment_id}' not found in project '{project_id}'."
            )
        timestamp = (
            self._aware(created_at, "created_at")
            if created_at is not None
            else datetime.now(timezone.utc)
        )
        row = PromptExperimentVariant(
            id=variant_id or uuid4(),
            experiment_id=experiment_id,
            prompt_id=experiment.prompt_id,
            prompt_version_id=prompt_version_id,
            version_number=version_number,
            key=key,
            traffic_weight=traffic_weight,
            created_at=timestamp,
        )
        await self._flush_translated(row)
        return variant_to_record(row)

    async def get_experiment(
        self, project_id: UUID, experiment_id: UUID
    ) -> PromptExperimentRecord | None:
        pair = await self._query(project_id, experiment_id)
        return experiment_to_record(*pair) if pair else None

    async def get_variants(
        self, project_id: UUID, experiment_id: UUID
    ) -> list[PromptExperimentVariantRecord]:
        rows = (
            await self.session.scalars(
                select(PromptExperimentVariant)
                .join(
                    PromptExperiment,
                    PromptExperiment.id == PromptExperimentVariant.experiment_id,
                )
                .where(
                    PromptExperiment.project_id == project_id,
                    PromptExperiment.id == experiment_id,
                    PromptExperiment.deleted_at.is_(None),
                )
                .order_by(
                    PromptExperimentVariant.created_at,
                    PromptExperimentVariant.id,
                )
            )
        ).all()
        return [variant_to_record(row) for row in rows]

    async def get_variants_for_experiments(
        self,
        project_id: UUID,
        experiment_ids: Sequence[UUID],
    ) -> dict[UUID, list[PromptExperimentVariantRecord]]:
        if not experiment_ids:
            return {}
        rows = (
            await self.session.scalars(
                select(PromptExperimentVariant)
                .join(
                    PromptExperiment,
                    PromptExperiment.id == PromptExperimentVariant.experiment_id,
                )
                .where(
                    PromptExperiment.project_id == project_id,
                    PromptExperiment.id.in_(experiment_ids),
                    PromptExperiment.deleted_at.is_(None),
                )
                .order_by(
                    PromptExperimentVariant.experiment_id,
                    PromptExperimentVariant.created_at,
                    PromptExperimentVariant.id,
                )
            )
        ).all()
        result: dict[UUID, list[PromptExperimentVariantRecord]] = {}
        for row in rows:
            result.setdefault(row.experiment_id, []).append(variant_to_record(row))
        return result

    async def list_experiments(
        self,
        project_id: UUID,
        *,
        cursor: str | None = None,
        limit: int = 50,
    ) -> tuple[list[PromptExperimentRecord], str | None]:
        if not 1 <= limit <= 100:
            raise ValueError("Experiment limit must be between 1 and 100.")
        query = (
            select(PromptExperiment, Prompt.name)
            .join(Prompt, Prompt.id == PromptExperiment.prompt_id)
            .where(
                PromptExperiment.project_id == project_id,
                PromptExperiment.deleted_at.is_(None),
            )
        )
        if cursor is not None:
            cursor_ts, cursor_id = decode_cursor(cursor)
            query = query.where(
                or_(
                    PromptExperiment.created_at > cursor_ts,
                    and_(
                        PromptExperiment.created_at == cursor_ts,
                        PromptExperiment.id > cursor_id,
                    ),
                )
            )
        rows = (
            await self.session.execute(
                query.order_by(PromptExperiment.created_at, PromptExperiment.id).limit(
                    limit + 1
                )
            )
        ).all()
        has_more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = (
            encode_cursor(rows[-1][0].created_at, rows[-1][0].id) if has_more else None
        )
        return [experiment_to_record(row, name) for row, name in rows], next_cursor

    async def has_running_experiment(self, project_id: UUID, prompt_id: UUID) -> bool:
        result = await self.session.scalar(
            select(
                exists().where(
                    PromptExperiment.project_id == project_id,
                    PromptExperiment.prompt_id == prompt_id,
                    PromptExperiment.status == "running",
                    PromptExperiment.deleted_at.is_(None),
                )
            )
        )
        return bool(result)

    async def has_active_experiment_with_fallback_label(
        self, project_id: UUID, prompt_id: UUID, label_value: str
    ) -> bool:
        result = await self.session.scalar(
            select(
                exists().where(
                    PromptExperiment.project_id == project_id,
                    PromptExperiment.prompt_id == prompt_id,
                    PromptExperiment.status != "completed",
                    PromptExperiment.fallback_type == "label",
                    PromptExperiment.fallback_label == label_value,
                    PromptExperiment.deleted_at.is_(None),
                )
            )
        )
        return bool(result)

    async def set_status(
        self,
        project_id: UUID,
        experiment_id: UUID,
        status: str,
        *,
        expected_status: str | None = None,
        updated_at: datetime | None = None,
    ) -> PromptExperimentRecord | None:
        pair = await self._query(project_id, experiment_id, lock=True)
        if pair is None:
            return None
        row, prompt_name = pair
        if expected_status is not None and row.status != expected_status:
            return None
        row.status = status
        row.updated_at = (
            self._aware(updated_at, "updated_at")
            if updated_at is not None
            else datetime.now(timezone.utc)
        )
        await self.session.flush()
        return experiment_to_record(row, prompt_name)
