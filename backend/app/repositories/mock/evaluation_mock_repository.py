"""In-memory async evaluation schema, run, and payload storage."""

from __future__ import annotations

import base64
from collections.abc import Sequence
import copy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from typing import TYPE_CHECKING, Any, Iterable
from uuid import UUID, uuid4

from app.interfaces.repositories.errors import DuplicateEntityError
from app.models.constants import VALID_RUN_SOURCES, VALID_RUN_STATUSES
from app.models.evaluation import (
    EvaluationSchemaRecord,
    EvaluationSchemaVersionRecord,
    RunPayloadRecord,
    RunRecord,
)
from collections import defaultdict
from app.models.experiment import NumericAggregateRecord, VariantRunMetricsRecord

from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID
from app.repositories.mock.prompt_mock_repository import SEED_WELCOME_V1_ID

if TYPE_CHECKING:
    from app.interfaces.repositories.prompt_repository import PromptRepositoryProtocol

SEED_EVALUATION_SCHEMA_ID = UUID("33333333-3333-3333-3333-333333333333")
SEED_RUN_IDS = (
    UUID("44444444-4444-4444-4444-444444444441"),
    UUID("44444444-4444-4444-4444-444444444442"),
    UUID("44444444-4444-4444-4444-444444444443"),
)


class MockEvaluationRepository:
    """Shared in-memory async repository for evaluation schemas and prompt runs."""

    VALID_SOURCES = VALID_RUN_SOURCES
    VALID_STATUSES = VALID_RUN_STATUSES

    def __init__(
        self,
        prompt_repository: PromptRepositoryProtocol | None = None,
    ) -> None:
        self.prompt_repository = prompt_repository
        self._schemas: dict[UUID, EvaluationSchemaRecord] = {}
        self._schema_names: dict[tuple[UUID, str], UUID] = {}
        self._versions: dict[tuple[UUID, int], EvaluationSchemaVersionRecord] = {}
        self._runs: dict[UUID, RunRecord] = {}
        self._payloads: dict[UUID, RunPayloadRecord] = {}
        self._idempotency_keys: dict[tuple[UUID, str], tuple[UUID, str | None]] = {}
        self._seed_data()

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def _copy(value: Any) -> Any:
        return copy.deepcopy(value)

    @staticmethod
    def _copy_schema(record: EvaluationSchemaRecord) -> EvaluationSchemaRecord:
        return copy.copy(record)

    @classmethod
    def _copy_version(
        cls, record: EvaluationSchemaVersionRecord
    ) -> EvaluationSchemaVersionRecord:
        return EvaluationSchemaVersionRecord(
            schema_id=record.schema_id,
            version=record.version,
            fields=cls._copy(record.fields),
            created_at=record.created_at,
        )

    @classmethod
    def _copy_run(cls, record: RunRecord) -> RunRecord:
        return RunRecord(
            id=record.id,
            created_at=record.created_at,
            project_id=record.project_id,
            prompt_version_id=record.prompt_version_id,
            experiment_id=record.experiment_id,
            evaluation_schema_id=record.evaluation_schema_id,
            evaluation_schema_version=record.evaluation_schema_version,
            api_key_id=record.api_key_id,
            user_id=record.user_id,
            source=record.source,
            status=record.status,
            error_code=record.error_code,
            model=record.model,
            latency_ms=record.latency_ms,
            input_tokens=record.input_tokens,
            output_tokens=record.output_tokens,
            cost_micros=record.cost_micros,
            eval_scores=cls._copy(record.eval_scores),
        )

    @classmethod
    def _copy_payload(cls, record: RunPayloadRecord) -> RunPayloadRecord:
        return RunPayloadRecord(
            run_id=record.run_id,
            created_at=record.created_at,
            input_variables=cls._copy(record.input_variables),
            raw_output=cls._copy(record.raw_output),
        )

    def reset(self) -> None:
        """Restore the repository to its seeded state."""
        self._schemas.clear()
        self._schema_names.clear()
        self._versions.clear()
        self._runs.clear()
        self._payloads.clear()
        self._idempotency_keys.clear()
        self._seed_data()

    def snapshot_state(self) -> dict[str, Any]:
        return copy.deepcopy(
            {
                "schemas": self._schemas,
                "schema_names": self._schema_names,
                "versions": self._versions,
                "runs": self._runs,
                "payloads": self._payloads,
                "idempotency_keys": self._idempotency_keys,
            }
        )

    def restore_state(self, snapshot: dict[str, Any]) -> None:
        restored = copy.deepcopy(snapshot)
        self._schemas = restored["schemas"]
        self._schema_names = restored["schema_names"]
        self._versions = restored["versions"]
        self._runs = restored["runs"]
        self._payloads = restored["payloads"]
        self._idempotency_keys = restored["idempotency_keys"]

    def _create_schema_sync(
        self,
        project_id: UUID,
        name: str,
        fields: dict[str, Any],
        *,
        schema_id: UUID | None = None,
        created_at: datetime | None = None,
    ) -> EvaluationSchemaRecord:
        normalized_name = name.strip()
        if not normalized_name:
            raise ValueError("Schema name cannot be empty.")
        if (project_id, normalized_name) in self._schema_names:
            raise DuplicateEntityError(
                f"Evaluation schema '{normalized_name}' already exists in project '{project_id}'.",
                entity="evaluation_schema",
                field="name",
                value=normalized_name,
                constraint="uq_evaluation_schemas_project_id_name",
            )
        timestamp = created_at or self._now()
        record = EvaluationSchemaRecord(
            id=schema_id or uuid4(),
            project_id=project_id,
            name=normalized_name,
            latest_version=1,
            created_at=timestamp,
            updated_at=timestamp,
        )
        self._schemas[record.id] = record
        self._schema_names[(project_id, normalized_name)] = record.id
        self._versions[(record.id, 1)] = EvaluationSchemaVersionRecord(
            schema_id=record.id,
            version=1,
            fields=self._copy(fields),
            created_at=timestamp,
        )
        return self._copy_schema(record)

    def _create_run_sync(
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
        if source not in self.VALID_SOURCES:
            raise ValueError(f"Invalid run source '{source}'.")
        if status not in self.VALID_STATUSES:
            raise ValueError(f"Invalid run status '{status}'.")
        if latency_ms < 0 or input_tokens < 0 or output_tokens < 0 or cost_micros < 0:
            raise ValueError("Run metrics cannot be negative.")
        if evaluation_schema_id is not None:
            schema = self._schemas.get(evaluation_schema_id)
            if schema is None or schema.project_id != project_id:
                raise KeyError(f"Evaluation schema '{evaluation_schema_id}' not found.")
            version = evaluation_schema_version or schema.latest_version
            if (evaluation_schema_id, version) not in self._versions:
                raise KeyError(f"Evaluation schema version {version} not found.")
            evaluation_schema_version = version
        elif evaluation_schema_version is not None:
            raise ValueError("evaluation_schema_version requires evaluation_schema_id.")

        timestamp = created_at or self._now()
        record = RunRecord(
            id=run_id or uuid4(),
            created_at=timestamp,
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
            eval_scores=self._copy(eval_scores),
        )
        if idempotency_key is not None:
            if not idempotency_key.strip() or len(idempotency_key) > 128:
                raise ValueError("Invalid idempotency key.")
            if (project_id, idempotency_key) in self._idempotency_keys:
                raise DuplicateEntityError(
                    f"Idempotency key '{idempotency_key}' already exists in project '{project_id}'.",
                    entity="run_idempotency_key",
                    field="idempotency_key",
                    value=idempotency_key,
                    constraint="pk_run_idempotency_keys",
                )
        if record.id in self._runs:
            raise DuplicateEntityError(
                f"Run '{record.id}' already exists.",
                entity="run",
                field="id",
                value=str(record.id),
                constraint="pk_runs",
            )
        self._runs[record.id] = record
        self._payloads[record.id] = RunPayloadRecord(
            run_id=record.id,
            created_at=timestamp,
            input_variables=self._copy(input_variables or {}),
            raw_output=self._copy(raw_output),
        )
        if idempotency_key is not None:
            self._idempotency_keys[(project_id, idempotency_key)] = (
                record.id,
                request_hash,
            )
        return self._copy_run(record)

    def _seed_data(self) -> None:
        now = self._now()
        created_at = now - timedelta(days=1)
        schema = self._create_schema_sync(
            project_id=SEED_PROJECT_ID,
            name="quality-review",
            fields={
                "type": "object",
                "properties": {
                    "accuracy": {"type": "number", "minimum": 0, "maximum": 1}
                },
            },
            schema_id=SEED_EVALUATION_SCHEMA_ID,
            created_at=created_at,
        )
        run_times = (
            now - timedelta(minutes=3),
            now - timedelta(minutes=2),
            now - timedelta(minutes=1),
        )
        for run_id, run_time, status in zip(
            SEED_RUN_IDS, run_times, ("success", "error", "timeout")
        ):
            self._create_run_sync(
                project_id=SEED_PROJECT_ID,
                prompt_version_id=SEED_WELCOME_V1_ID,
                source="sdk",
                status=status,
                model="gpt-4.1",
                latency_ms=1200,
                input_tokens=40,
                output_tokens=80 if status == "success" else 0,
                cost_micros=900 if status == "success" else 0,
                evaluation_schema_id=schema.id,
                evaluation_schema_version=1,
                eval_scores={"accuracy": 0.92} if status == "success" else None,
                input_variables={"user_name": "Ada", "company": "Pucket"},
                raw_output={"text": "Welcome, Ada!"} if status == "success" else None,
                error_code=None if status == "success" else status.upper(),
                run_id=run_id,
                created_at=run_time,
            )

    async def create_schema(
        self,
        project_id: UUID,
        name: str,
        fields: dict[str, Any],
        *,
        schema_id: UUID | None = None,
        created_at: datetime | None = None,
    ) -> EvaluationSchemaRecord:
        return self._create_schema_sync(
            project_id,
            name,
            fields,
            schema_id=schema_id,
            created_at=created_at,
        )

    async def get_schema(
        self, project_id: UUID, schema_id: UUID
    ) -> EvaluationSchemaRecord | None:
        record = self._schemas.get(schema_id)
        if record is None or record.project_id != project_id:
            return None
        return self._copy_schema(record)

    async def list_schemas(
        self,
        project_id: UUID,
        *,
        include_archived: bool = False,
        cursor: str | None = None,
        limit: int = 50,
    ) -> tuple[list[EvaluationSchemaRecord], str | None]:
        if limit < 1 or limit > 100:
            raise ValueError("Schema limit must be between 1 and 100.")
        records = [
            self._copy_schema(schema)
            for schema in self._schemas.values()
            if schema.project_id == project_id
            and (include_archived or schema.archived_at is None)
        ]
        records = sorted(
            records, key=lambda schema: (schema.created_at, str(schema.id))
        )
        if cursor:
            cursor_time, cursor_id = self._decode_cursor(cursor)
            records = [
                schema
                for schema in records
                if (schema.created_at, str(schema.id)) > (cursor_time, str(cursor_id))
            ]
        page = records[:limit]
        next_cursor = (
            self._encode_cursor(page[-1].created_at, page[-1].id)
            if len(records) > limit
            else None
        )
        return page, next_cursor

    async def update_schema(
        self,
        project_id: UUID,
        schema_id: UUID,
        *,
        name: str | None = None,
        archived_at: datetime | None = None,
        updated_at: datetime | None = None,
    ) -> EvaluationSchemaRecord | None:
        record = self._schemas.get(schema_id)
        if record is None or record.project_id != project_id:
            return None
        new_name = record.name
        new_archived_at = record.archived_at
        changed = False
        if name is not None:
            normalized_name = name.strip()
            if not normalized_name:
                raise ValueError("Schema name cannot be empty.")
            existing = self._schema_names.get((record.project_id, normalized_name))
            if existing is not None and existing != schema_id:
                raise DuplicateEntityError(
                    f"Evaluation schema '{normalized_name}' already exists in project '{record.project_id}'.",
                    entity="evaluation_schema",
                    field="name",
                    value=normalized_name,
                    constraint="uq_evaluation_schemas_project_id_name",
                )
            if normalized_name != record.name:
                self._schema_names.pop((record.project_id, record.name), None)
                self._schema_names[(record.project_id, normalized_name)] = schema_id
                new_name = normalized_name
                changed = True
        if archived_at is not None and record.archived_at is None:
            new_archived_at = archived_at
            changed = True
        if changed:
            record = replace(
                record,
                name=new_name,
                archived_at=new_archived_at,
                updated_at=updated_at or self._now(),
            )
            self._schemas[schema_id] = record
        return self._copy_schema(record)

    async def restore_schema(
        self,
        project_id: UUID,
        schema_id: UUID,
        *,
        updated_at: datetime | None = None,
    ) -> EvaluationSchemaRecord | None:
        record = self._schemas.get(schema_id)
        if record is None or record.project_id != project_id:
            return None
        if record.archived_at is not None:
            record = replace(
                record,
                archived_at=None,
                updated_at=updated_at or self._now(),
            )
            self._schemas[schema_id] = record
        return self._copy_schema(record)

    async def create_schema_version(
        self,
        project_id: UUID,
        schema_id: UUID,
        fields: dict[str, Any],
        *,
        created_at: datetime | None = None,
    ) -> EvaluationSchemaVersionRecord:
        schema = self._schemas.get(schema_id)
        if schema is None or schema.project_id != project_id:
            raise KeyError(f"Evaluation schema '{schema_id}' not found.")
        if schema.archived_at is not None:
            raise ValueError(
                "Cannot create a version for an archived evaluation schema."
            )
        version = schema.latest_version + 1
        timestamp = created_at or self._now()
        record = EvaluationSchemaVersionRecord(
            schema_id, version, self._copy(fields), timestamp
        )
        self._versions[(schema_id, version)] = record
        self._schemas[schema_id] = replace(
            schema, latest_version=version, updated_at=timestamp
        )
        return self._copy_version(record)

    async def get_schema_version(
        self, project_id: UUID, schema_id: UUID, version: int
    ) -> EvaluationSchemaVersionRecord | None:
        schema = self._schemas.get(schema_id)
        if schema is None or schema.project_id != project_id:
            return None
        record = self._versions.get((schema_id, version))
        return self._copy_version(record) if record else None

    async def get_latest_schema_versions(
        self, project_id: UUID, schema_ids: Sequence[UUID]
    ) -> dict[UUID, EvaluationSchemaVersionRecord]:
        if not schema_ids:
            return {}
        result: dict[UUID, EvaluationSchemaVersionRecord] = {}
        for sid in schema_ids:
            schema = self._schemas.get(sid)
            if schema is None or schema.project_id != project_id:
                continue
            version_record = self._versions.get((sid, schema.latest_version))
            if version_record is not None:
                result[sid] = self._copy_version(version_record)
        return result

    async def list_schema_versions(
        self, project_id: UUID, schema_id: UUID
    ) -> list[EvaluationSchemaVersionRecord]:
        schema = self._schemas.get(schema_id)
        if schema is None or schema.project_id != project_id:
            return []
        records = [
            record for (sid, _), record in self._versions.items() if sid == schema_id
        ]
        return [
            self._copy_version(record)
            for record in sorted(records, key=lambda item: item.version, reverse=True)
        ]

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
        if self.prompt_repository is not None:
            prompt_version = await self.prompt_repository.get_prompt_version_by_id(
                project_id, prompt_version_id
            )
            if prompt_version is None:
                raise KeyError(
                    f"Prompt version '{prompt_version_id}' not found in project '{project_id}'."
                )
        return self._create_run_sync(
            project_id=project_id,
            prompt_version_id=prompt_version_id,
            experiment_id=experiment_id,
            source=source,
            status=status,
            model=model,
            latency_ms=latency_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_micros=cost_micros,
            evaluation_schema_id=evaluation_schema_id,
            evaluation_schema_version=evaluation_schema_version,
            api_key_id=api_key_id,
            user_id=user_id,
            error_code=error_code,
            eval_scores=eval_scores,
            input_variables=input_variables,
            raw_output=raw_output,
            run_id=run_id,
            created_at=created_at,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )

    async def get_run_by_idempotency_key(
        self, project_id: UUID, idempotency_key: str
    ) -> tuple[RunRecord, str | None] | None:
        entry = self._idempotency_keys.get((project_id, idempotency_key))
        if entry is None:
            return None
        run_id, request_hash = entry
        record = self._runs.get(run_id)
        if record is None or record.project_id != project_id:
            return None
        return self._copy_run(record), request_hash

    async def get_run(self, project_id: UUID, run_id: UUID) -> RunRecord | None:
        record = self._runs.get(run_id)
        if record is None or record.project_id != project_id:
            return None
        return self._copy_run(record)

    async def get_run_payload(
        self,
        project_id: UUID,
        run_id: UUID,
    ) -> RunPayloadRecord | None:
        run = self._runs.get(run_id)
        if run is None or run.project_id != project_id:
            return None
        payload = self._payloads.get(run_id)
        if payload is None:
            return None
        return self._copy_payload(payload)

    @staticmethod
    def _encode_cursor(created_at: datetime, run_id: UUID) -> str:
        value = json.dumps([created_at.isoformat(), str(run_id)]).encode()
        return base64.urlsafe_b64encode(value).decode().rstrip("=")

    @staticmethod
    def _decode_cursor(cursor: str) -> tuple[datetime, UUID]:
        try:
            padded = cursor + "=" * (-len(cursor) % 4)
            created_at, run_id = json.loads(base64.urlsafe_b64decode(padded).decode())
            parsed_at = datetime.fromisoformat(created_at)
            if parsed_at.tzinfo is None or parsed_at.utcoffset() is None:
                raise ValueError("Cursor timestamp must be timezone-aware.")
            return parsed_at, UUID(run_id)
        except (ValueError, TypeError) as exc:
            raise ValueError("Invalid pagination cursor.") from exc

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
        if limit < 1 or limit > 100:
            raise ValueError("Run limit must be between 1 and 100.")
        if status is not None and status not in self.VALID_STATUSES:
            raise ValueError(f"Invalid run status '{status}'.")
        if source is not None and source not in self.VALID_SOURCES:
            raise ValueError(f"Invalid run source '{source}'.")
        records: Iterable[RunRecord] = (
            run for run in self._runs.values() if run.project_id == project_id
        )
        if prompt_version_id is not None:
            records = (
                run for run in records if run.prompt_version_id == prompt_version_id
            )
        if experiment_id is not None:
            records = (run for run in records if run.experiment_id == experiment_id)
        if status is not None:
            records = (run for run in records if run.status == status)
        if source is not None:
            records = (run for run in records if run.source == source)
        if model is not None:
            records = (run for run in records if run.model == model)
        if evaluation_schema_id is not None:
            records = (
                run
                for run in records
                if run.evaluation_schema_id == evaluation_schema_id
            )
        matched = list(records)
        if prompt_name is not None and self.prompt_repository is not None:
            filtered: list[RunRecord] = []
            for run in matched:
                prompt_version = await self.prompt_repository.get_prompt_version_by_id(
                    project_id, run.prompt_version_id
                )
                if (
                    prompt_version is not None
                    and prompt_version.prompt_name == prompt_name
                ):
                    filtered.append(run)
            matched = filtered
        sorted_records = sorted(
            matched, key=lambda run: (run.created_at, str(run.id)), reverse=True
        )
        if cursor:
            cursor_time, cursor_id = self._decode_cursor(cursor)
            sorted_records = [
                run
                for run in sorted_records
                if (run.created_at, str(run.id)) < (cursor_time, str(cursor_id))
            ]
        page = sorted_records[:limit]
        next_cursor = (
            self._encode_cursor(page[-1].created_at, page[-1].id)
            if len(sorted_records) > limit
            else None
        )
        return [self._copy_run(run) for run in page], next_cursor

    @staticmethod
    def _aggregate_values(
        values: list[int | float],
    ) -> NumericAggregateRecord | None:
        if not values:
            return None
        return NumericAggregateRecord(
            count=len(values),
            average=sum(values) / len(values),
            minimum=float(min(values)),
            maximum=float(max(values)),
        )

    async def aggregate_experiment_runs(
        self,
        project_id: UUID,
        experiment_id: UUID,
    ) -> dict[UUID, VariantRunMetricsRecord]:
        runs_by_version: dict[UUID, list[RunRecord]] = defaultdict(list)
        for run in self._runs.values():
            if run.project_id == project_id and run.experiment_id == experiment_id:
                runs_by_version[run.prompt_version_id].append(run)

        result: dict[UUID, VariantRunMetricsRecord] = {}
        for version_id, version_runs in runs_by_version.items():
            eval_values: dict[str, list[int | float]] = defaultdict(list)
            for run in version_runs:
                if run.eval_scores is None:
                    continue
                for name, value in run.eval_scores.items():
                    if isinstance(value, bool) or not isinstance(value, (int, float)):
                        continue
                    eval_values[name].append(value)

            result[version_id] = VariantRunMetricsRecord(
                prompt_version_id=version_id,
                run_count=len(version_runs),
                success_count=sum(run.status == "success" for run in version_runs),
                error_count=sum(run.status == "error" for run in version_runs),
                timeout_count=sum(run.status == "timeout" for run in version_runs),
                latency_ms=self._aggregate_values(
                    [run.latency_ms for run in version_runs]
                ),
                input_tokens=self._aggregate_values(
                    [run.input_tokens for run in version_runs]
                ),
                output_tokens=self._aggregate_values(
                    [run.output_tokens for run in version_runs]
                ),
                cost_micros=self._aggregate_values(
                    [run.cost_micros for run in version_runs]
                ),
                evaluation_scores={
                    name: agg
                    for name, values in eval_values.items()
                    if (agg := self._aggregate_values(values)) is not None
                },
            )
        return result
