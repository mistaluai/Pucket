from __future__ import annotations

import base64
import copy
import json
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any, NoReturn
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    EvaluationSchema,
    EvaluationSchemaVersion,
    Prompt,
    PromptVersion,
    Run,
    RunIdempotencyKey,
    RunPayload,
)
from app.interfaces.repositories.evaluation_repository import (
    EvaluationRepositoryProtocol,
)
from app.models.constants import VALID_RUN_SOURCES, VALID_RUN_STATUSES
from app.models.evaluation import (
    EvaluationSchemaRecord,
    EvaluationSchemaVersionRecord,
    RunPayloadRecord,
    RunRecord,
)
from app.repositories.postgres.errors import translate_integrity_error
from app.repositories.postgres.mappers import (
    payload_to_record,
    run_to_record,
    schema_to_record,
    schema_version_to_record,
)
from sqlalchemy import and_, func, or_, select, text
from app.models.experiment import NumericAggregateRecord, VariantRunMetricsRecord


class PostgresEvaluationRepository(EvaluationRepositoryProtocol):
    """PostgreSQL persistence for evaluation schemas, runs, and payloads."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @staticmethod
    def _aware(value: datetime, field_name: str) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{field_name} must be timezone-aware.")
        return value

    @staticmethod
    def _encode_cursor(created_at: datetime, row_id: UUID) -> str:
        value = json.dumps([created_at.isoformat(), str(row_id)]).encode()
        return base64.urlsafe_b64encode(value).decode().rstrip("=")

    @classmethod
    def _decode_cursor(cls, cursor: str) -> tuple[datetime, UUID]:
        try:
            padded = cursor + "=" * (-len(cursor) % 4)
            created_at, row_id = json.loads(base64.urlsafe_b64decode(padded).decode())
            timestamp = cls._aware(
                datetime.fromisoformat(created_at), "Cursor timestamp"
            )
            return timestamp, UUID(row_id)
        except (ValueError, TypeError) as exc:
            raise ValueError("Invalid pagination cursor.") from exc

    @staticmethod
    def _raise_translated_integrity(exc: IntegrityError) -> NoReturn:
        translated = translate_integrity_error(exc)
        if translated is not None:
            raise translated from exc
        raise exc

    async def create_schema(
        self,
        project_id: UUID,
        name: str,
        fields: dict[str, Any],
        *,
        schema_id: UUID | None = None,
        created_at: datetime | None = None,
    ) -> EvaluationSchemaRecord:
        now = (
            self._aware(created_at, "created_at")
            if created_at
            else datetime.now(timezone.utc)
        )
        schema = EvaluationSchema(
            id=schema_id or uuid4(),
            project_id=project_id,
            name=name.strip(),
            latest_version=1,
            created_at=now,
            updated_at=now,
        )
        version = EvaluationSchemaVersion(
            schema_id=schema.id,
            version=1,
            fields=copy.deepcopy(fields),
            created_at=now,
        )
        try:
            await self.session.flush()
            async with self.session.begin_nested():
                self.session.add_all([schema, version])
                await self.session.flush()
        except IntegrityError as exc:
            self._raise_translated_integrity(exc)
        return schema_to_record(schema)

    async def get_schema(
        self, project_id: UUID, schema_id: UUID
    ) -> EvaluationSchemaRecord | None:
        row = await self.session.scalar(
            select(EvaluationSchema).where(
                EvaluationSchema.id == schema_id,
                EvaluationSchema.project_id == project_id,
                EvaluationSchema.deleted_at.is_(None),
            )
        )
        return schema_to_record(row) if row else None

    async def list_schemas(
        self,
        project_id: UUID,
        *,
        include_archived: bool = False,
        cursor: str | None = None,
        limit: int = 50,
    ) -> tuple[list[EvaluationSchemaRecord], str | None]:
        if not 1 <= limit <= 100:
            raise ValueError("Schema limit must be between 1 and 100.")
        query = select(EvaluationSchema).where(
            EvaluationSchema.project_id == project_id,
            EvaluationSchema.deleted_at.is_(None),
        )
        if not include_archived:
            query = query.where(EvaluationSchema.archived_at.is_(None))
        if cursor:
            timestamp, row_id = self._decode_cursor(cursor)
            query = query.where(
                or_(
                    EvaluationSchema.created_at > timestamp,
                    and_(
                        EvaluationSchema.created_at == timestamp,
                        EvaluationSchema.id > row_id,
                    ),
                )
            )
        rows = (
            await self.session.scalars(
                query.order_by(EvaluationSchema.created_at, EvaluationSchema.id).limit(
                    limit + 1
                )
            )
        ).all()
        has_more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = (
            self._encode_cursor(rows[-1].created_at, rows[-1].id) if has_more else None
        )
        return [schema_to_record(row) for row in rows], next_cursor

    async def update_schema(
        self,
        project_id: UUID,
        schema_id: UUID,
        *,
        name: str | None = None,
        archived_at: datetime | None = None,
        updated_at: datetime | None = None,
    ) -> EvaluationSchemaRecord | None:
        if archived_at is not None:
            archived_at = self._aware(archived_at, "archived_at")
        if updated_at is not None:
            updated_at = self._aware(updated_at, "updated_at")
        row = await self.session.scalar(
            select(EvaluationSchema).where(
                EvaluationSchema.id == schema_id,
                EvaluationSchema.project_id == project_id,
                EvaluationSchema.deleted_at.is_(None),
            )
        )
        if row is None:
            return None
        try:
            await self.session.flush()
            async with self.session.begin_nested():
                changed = False
                if name is not None and name.strip() != row.name:
                    row.name = name.strip()
                    changed = True
                if archived_at is not None and row.archived_at is None:
                    row.archived_at = archived_at
                    changed = True
                if changed:
                    row.updated_at = updated_at or datetime.now(timezone.utc)
                    await self.session.flush()
        except IntegrityError as exc:
            self._raise_translated_integrity(exc)
        return schema_to_record(row)

    async def restore_schema(
        self, project_id: UUID, schema_id: UUID, *, updated_at: datetime | None = None
    ) -> EvaluationSchemaRecord | None:
        if updated_at is not None:
            updated_at = self._aware(updated_at, "updated_at")
        row = await self.session.scalar(
            select(EvaluationSchema).where(
                EvaluationSchema.id == schema_id,
                EvaluationSchema.project_id == project_id,
                EvaluationSchema.deleted_at.is_(None),
            )
        )
        if row is None:
            return None
        if row.archived_at is not None:
            row.archived_at = None
            row.updated_at = updated_at or datetime.now(timezone.utc)
        await self.session.flush()
        return schema_to_record(row)

    async def create_schema_version(
        self,
        project_id: UUID,
        schema_id: UUID,
        fields: dict[str, Any],
        *,
        created_at: datetime | None = None,
    ) -> EvaluationSchemaVersionRecord:
        now = (
            self._aware(created_at, "created_at")
            if created_at
            else datetime.now(timezone.utc)
        )
        schema = await self.session.scalar(
            select(EvaluationSchema)
            .where(
                EvaluationSchema.id == schema_id,
                EvaluationSchema.project_id == project_id,
                EvaluationSchema.deleted_at.is_(None),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if schema is None:
            raise KeyError(f"Evaluation schema '{schema_id}' not found.")
        if schema.archived_at is not None:
            raise ValueError(
                "Cannot create a version for an archived evaluation schema."
            )
        version = schema.latest_version + 1
        row = EvaluationSchemaVersion(
            schema_id=schema.id,
            version=version,
            fields=copy.deepcopy(fields),
            created_at=now,
        )
        schema.latest_version = version
        schema.updated_at = now
        self.session.add(row)
        await self.session.flush()
        return schema_version_to_record(row)

    async def get_schema_version(
        self, project_id: UUID, schema_id: UUID, version: int
    ) -> EvaluationSchemaVersionRecord | None:
        allowed_schema = select(EvaluationSchema.id).where(
            EvaluationSchema.id == schema_id,
            EvaluationSchema.project_id == project_id,
            EvaluationSchema.deleted_at.is_(None),
        )
        row = await self.session.scalar(
            select(EvaluationSchemaVersion).where(
                EvaluationSchemaVersion.schema_id.in_(allowed_schema),
                EvaluationSchemaVersion.version == version,
            )
        )
        return schema_version_to_record(row) if row else None

    async def get_latest_schema_versions(
        self, project_id: UUID, schema_ids: Sequence[UUID]
    ) -> dict[UUID, EvaluationSchemaVersionRecord]:
        if not schema_ids:
            return {}
        rows = (
            await self.session.scalars(
                select(EvaluationSchemaVersion)
                .join(
                    EvaluationSchema,
                    and_(
                        EvaluationSchema.id == EvaluationSchemaVersion.schema_id,
                        EvaluationSchema.latest_version
                        == EvaluationSchemaVersion.version,
                    ),
                )
                .where(
                    EvaluationSchema.project_id == project_id,
                    EvaluationSchema.id.in_(schema_ids),
                    EvaluationSchema.deleted_at.is_(None),
                )
            )
        ).all()
        return {row.schema_id: schema_version_to_record(row) for row in rows}

    async def list_schema_versions(
        self, project_id: UUID, schema_id: UUID
    ) -> list[EvaluationSchemaVersionRecord]:
        if await self.get_schema(project_id, schema_id) is None:
            return []
        rows = (
            await self.session.scalars(
                select(EvaluationSchemaVersion)
                .where(EvaluationSchemaVersion.schema_id == schema_id)
                .order_by(EvaluationSchemaVersion.version.desc())
            )
        ).all()
        return [schema_version_to_record(row) for row in rows]

    async def create_run(
        self,
        *,
        project_id: UUID,
        prompt_version_id: UUID,
        experiment_id: UUID | None = None,
        source: str,
        status: str,
        model: str,
        latency_ms: int,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cost_micros: int = 0,
        evaluation_schema_id: UUID | None = None,
        evaluation_schema_version: int | None = None,
        api_key_id: UUID | None = None,
        user_id: UUID | None = None,
        error_code: str | None = None,
        eval_scores: dict[str, Any] | None = None,
        input_variables: dict[str, Any] | None = None,
        raw_output: Any = None,
        run_id: UUID | None = None,
        created_at: datetime | None = None,
        idempotency_key: str | None = None,
        request_hash: str | None = None,
    ) -> RunRecord:
        if (evaluation_schema_id is None) != (evaluation_schema_version is None):
            raise ValueError(
                "evaluation_schema_id and evaluation_schema_version must be provided together."
            )
        prompt = await self.session.scalar(
            select(PromptVersion).where(
                PromptVersion.id == prompt_version_id,
                PromptVersion.project_id == project_id,
            )
        )
        if prompt is None:
            raise KeyError(
                f"Prompt version '{prompt_version_id}' not found in project '{project_id}'."
            )
        if (
            evaluation_schema_id is not None
            and evaluation_schema_version is not None
            and await self.get_schema_version(
                project_id, evaluation_schema_id, evaluation_schema_version
            )
            is None
        ):
            raise KeyError("Evaluation schema version not found.")
        now = (
            self._aware(created_at, "created_at")
            if created_at
            else datetime.now(timezone.utc)
        )
        run = Run(
            id=run_id or uuid4(),
            created_at=now,
            project_id=project_id,
            prompt_version_id=prompt_version_id,
            experiment_id=experiment_id,
            evaluation_schema_id=evaluation_schema_id,
            evaluation_schema_version=evaluation_schema_version,
            api_key_id=api_key_id,
            user_id=user_id,
            source=source,
            status=status,
            error_code=error_code,
            model=model,
            latency_ms=latency_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_micros=cost_micros,
            eval_scores=copy.deepcopy(eval_scores) if eval_scores is not None else None,
        )
        payload = RunPayload(
            run_id=run.id,
            created_at=now,
            input_variables=copy.deepcopy(input_variables) if input_variables else {},
            raw_output=copy.deepcopy(raw_output),
        )
        if idempotency_key is not None and (
            not idempotency_key.strip() or len(idempotency_key) > 128
        ):
            raise ValueError("Invalid idempotency key.")
        try:
            await self.session.flush()
            async with self.session.begin_nested():
                if idempotency_key is not None:
                    self.session.add(
                        RunIdempotencyKey(
                            project_id=project_id,
                            idempotency_key=idempotency_key,
                            run_id=run.id,
                            run_created_at=now,
                            request_hash=request_hash,
                            created_at=now,
                        )
                    )
                    # Flush key first so concurrent retries block on the unique PK lock.
                    await self.session.flush()
                self.session.add_all([run, payload])
                await self.session.flush()
        except IntegrityError as exc:
            self._raise_translated_integrity(exc)
        return run_to_record(run)

    async def get_run_by_idempotency_key(
        self, project_id: UUID, idempotency_key: str
    ) -> tuple[RunRecord, str | None] | None:
        key_row = await self.session.get(
            RunIdempotencyKey,
            (project_id, idempotency_key),
        )
        if key_row is None:
            return None
        row = await self.session.scalar(
            select(Run).where(
                Run.project_id == project_id,
                Run.id == key_row.run_id,
                Run.created_at == key_row.run_created_at,
            )
        )
        if row is None:
            return None
        return run_to_record(row), key_row.request_hash

    async def get_run(self, project_id: UUID, run_id: UUID) -> RunRecord | None:
        """ID-only lookup; PostgreSQL may scan run partitions without a time hint."""
        row = await self.session.scalar(
            select(Run)
            .where(Run.project_id == project_id, Run.id == run_id)
            .order_by(Run.created_at.desc())
        )
        return run_to_record(row) if row else None

    async def get_run_payload(
        self, project_id: UUID, run_id: UUID
    ) -> RunPayloadRecord | None:
        run = await self.get_run(project_id, run_id)
        if run is None:
            return None
        row = await self.session.scalar(
            select(RunPayload).where(
                RunPayload.run_id == run_id, RunPayload.created_at == run.created_at
            )
        )
        return payload_to_record(row) if row else None

    async def list_runs(
        self,
        project_id: UUID,
        *,
        prompt_name: str | None = None,
        prompt_version_id: UUID | None = None,
        experiment_id: UUID | None = None,
        status: str | None = None,
        source: str | None = None,
        model: str | None = None,
        evaluation_schema_id: UUID | None = None,
        cursor: str | None = None,
        limit: int = 50,
    ) -> tuple[list[RunRecord], str | None]:
        if not 1 <= limit <= 100:
            raise ValueError("Run limit must be between 1 and 100.")
        if status is not None and status not in VALID_RUN_STATUSES:
            raise ValueError(f"Invalid run status '{status}'.")
        if source is not None and source not in VALID_RUN_SOURCES:
            raise ValueError(f"Invalid run source '{source}'.")
        query = select(Run).where(Run.project_id == project_id)
        if prompt_name is not None:
            query = (
                query.join(PromptVersion, PromptVersion.id == Run.prompt_version_id)
                .join(Prompt, Prompt.id == PromptVersion.prompt_id)
                .where(Prompt.name == prompt_name)
            )
        if prompt_version_id is not None:
            query = query.where(Run.prompt_version_id == prompt_version_id)
        if experiment_id is not None:
            query = query.where(Run.experiment_id == experiment_id)
        if status is not None:
            query = query.where(Run.status == status)
        if source is not None:
            query = query.where(Run.source == source)
        if model is not None:
            query = query.where(Run.model == model)
        if evaluation_schema_id is not None:
            query = query.where(Run.evaluation_schema_id == evaluation_schema_id)
        if cursor:
            timestamp, row_id = self._decode_cursor(cursor)
            query = query.where(
                or_(
                    Run.created_at < timestamp,
                    and_(Run.created_at == timestamp, Run.id < row_id),
                )
            )
        rows = (
            await self.session.scalars(
                query.order_by(Run.created_at.desc(), Run.id.desc()).limit(limit + 1)
            )
        ).all()
        has_more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = (
            self._encode_cursor(rows[-1].created_at, rows[-1].id) if has_more else None
        )
        return [run_to_record(row) for row in rows], next_cursor

    async def aggregate_experiment_runs(
        self,
        project_id: UUID,
        experiment_id: UUID,
    ) -> dict[UUID, VariantRunMetricsRecord]:
        summary_rows = (
            await self.session.execute(
                select(
                    Run.prompt_version_id,
                    func.count().label("run_count"),
                    func.count().filter(Run.status == "success").label("success_count"),
                    func.count().filter(Run.status == "error").label("error_count"),
                    func.count().filter(Run.status == "timeout").label("timeout_count"),
                    func.avg(Run.latency_ms).label("latency_avg"),
                    func.min(Run.latency_ms).label("latency_min"),
                    func.max(Run.latency_ms).label("latency_max"),
                    func.avg(Run.input_tokens).label("input_avg"),
                    func.min(Run.input_tokens).label("input_min"),
                    func.max(Run.input_tokens).label("input_max"),
                    func.avg(Run.output_tokens).label("output_avg"),
                    func.min(Run.output_tokens).label("output_min"),
                    func.max(Run.output_tokens).label("output_max"),
                    func.avg(Run.cost_micros).label("cost_avg"),
                    func.min(Run.cost_micros).label("cost_min"),
                    func.max(Run.cost_micros).label("cost_max"),
                )
                .where(
                    Run.project_id == project_id,
                    Run.experiment_id == experiment_id,
                )
                .group_by(Run.prompt_version_id)
            )
        ).all()

        if not summary_rows:
            return {}

        score_rows = (
            await self.session.execute(
                text("""
                    SELECT
                        r.prompt_version_id,
                        kv.key AS score_name,
                        COUNT(*) AS score_count,
                        AVG((kv.value::text)::numeric) AS score_avg,
                        MIN((kv.value::text)::numeric) AS score_min,
                        MAX((kv.value::text)::numeric) AS score_max
                    FROM runs r
                    CROSS JOIN LATERAL jsonb_each(r.eval_scores) AS kv(key, value)
                    WHERE r.project_id = :project_id
                      AND r.experiment_id = :experiment_id
                      AND r.eval_scores IS NOT NULL
                      AND jsonb_typeof(kv.value) = 'number'
                    GROUP BY r.prompt_version_id, kv.key
                    """),
                {"project_id": project_id, "experiment_id": experiment_id},
            )
        ).all()

        scores_by_version: dict[UUID, dict[str, NumericAggregateRecord]] = {}
        for srow in score_rows:
            scores_by_version.setdefault(srow.prompt_version_id, {})[
                srow.score_name
            ] = NumericAggregateRecord(
                count=int(srow.score_count),
                average=float(srow.score_avg),
                minimum=float(srow.score_min),
                maximum=float(srow.score_max),
            )

        result: dict[UUID, VariantRunMetricsRecord] = {}
        for row in summary_rows:
            run_count = int(row.run_count)
            result[row.prompt_version_id] = VariantRunMetricsRecord(
                prompt_version_id=row.prompt_version_id,
                run_count=run_count,
                success_count=int(row.success_count),
                error_count=int(row.error_count),
                timeout_count=int(row.timeout_count),
                latency_ms=NumericAggregateRecord(
                    count=run_count,
                    average=float(row.latency_avg),
                    minimum=float(row.latency_min),
                    maximum=float(row.latency_max),
                ),
                input_tokens=NumericAggregateRecord(
                    count=run_count,
                    average=float(row.input_avg),
                    minimum=float(row.input_min),
                    maximum=float(row.input_max),
                ),
                output_tokens=NumericAggregateRecord(
                    count=run_count,
                    average=float(row.output_avg),
                    minimum=float(row.output_min),
                    maximum=float(row.output_max),
                ),
                cost_micros=NumericAggregateRecord(
                    count=run_count,
                    average=float(row.cost_avg),
                    minimum=float(row.cost_min),
                    maximum=float(row.cost_max),
                ),
                evaluation_scores=scores_by_version.get(row.prompt_version_id, {}),
            )
        return result
