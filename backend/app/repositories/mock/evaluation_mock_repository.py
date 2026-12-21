"""In-memory evaluation schema, run, and payload storage.

This repository intentionally mirrors the boundaries of the planned PostgreSQL
storage while keeping the API synchronous for the current mock service layer.
"""

from __future__ import annotations

import base64
import copy
import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional, Tuple
from uuid import UUID, uuid4
from app.models.constants import VALID_RUN_SOURCES, VALID_RUN_STATUSES

from app.models.evaluation import (
    EvaluationSchemaRecord,
    EvaluationSchemaVersionRecord,
    RunPayloadRecord,
    RunRecord,
)
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID
from app.repositories.mock.prompt_mock_repository import SEED_WELCOME_V1_ID

if TYPE_CHECKING:
    from app.repositories.mock.prompt_mock_repository import MockPromptRepository

SEED_EVALUATION_SCHEMA_ID = UUID("33333333-3333-3333-3333-333333333333")
SEED_RUN_IDS = (
    UUID("44444444-4444-4444-4444-444444444441"),
    UUID("44444444-4444-4444-4444-444444444442"),
    UUID("44444444-4444-4444-4444-444444444443"),
)


class PayloadExpiredError(LookupError):
    """Raised when a known run's payload is past the configured retention."""


class MockEvaluationRepository:
    """Shared in-memory repository for evaluation schemas and prompt runs."""

    VALID_SOURCES = VALID_RUN_SOURCES
    VALID_STATUSES = VALID_RUN_STATUSES

    def __init__(
        self,
        payload_retention: Optional[timedelta] = None,
        prompt_repository: Optional["MockPromptRepository"] = None,
    ) -> None:
        self.payload_retention = payload_retention
        self.prompt_repository = prompt_repository
        self._schemas: Dict[UUID, EvaluationSchemaRecord] = {}
        self._schema_names: Dict[Tuple[UUID, str], UUID] = {}
        self._versions: Dict[Tuple[UUID, int], EvaluationSchemaVersionRecord] = {}
        self._runs: Dict[UUID, RunRecord] = {}
        self._payloads: Dict[UUID, RunPayloadRecord] = {}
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
            evaluation_schema_id=record.evaluation_schema_id,
            evaluation_schema_version=record.evaluation_schema_version,
            api_key_id=record.api_key_id,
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
        self._seed_data()

    def snapshot_state(self) -> dict[str, Any]:
        return copy.deepcopy(
            {
                "schemas": self._schemas,
                "schema_names": self._schema_names,
                "versions": self._versions,
                "runs": self._runs,
                "payloads": self._payloads,
            }
        )

    def restore_state(self, snapshot: dict[str, Any]) -> None:
        restored = copy.deepcopy(snapshot)
        self._schemas = restored["schemas"]
        self._schema_names = restored["schema_names"]
        self._versions = restored["versions"]
        self._runs = restored["runs"]
        self._payloads = restored["payloads"]

    def _seed_data(self) -> None:
        created_at = datetime(2026, 12, 1, tzinfo=timezone.utc)
        schema = self.create_schema(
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
            datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc),
            datetime(2026, 12, 10, 10, 1, tzinfo=timezone.utc),
            datetime(2026, 12, 10, 10, 2, tzinfo=timezone.utc),
        )
        for run_id, run_time, status in zip(
            SEED_RUN_IDS, run_times, ("success", "error", "timeout")
        ):
            self.create_run(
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

    def create_schema(
        self,
        project_id: UUID,
        name: str,
        fields: Dict[str, Any],
        *,
        schema_id: Optional[UUID] = None,
        created_at: Optional[datetime] = None,
    ) -> EvaluationSchemaRecord:
        normalized_name = name.strip()
        if not normalized_name:
            raise ValueError("Schema name cannot be empty.")
        if (project_id, normalized_name) in self._schema_names:
            raise ValueError(
                f"Evaluation schema '{normalized_name}' already exists in project '{project_id}'."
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

    def get_schema(self, schema_id: UUID) -> Optional[EvaluationSchemaRecord]:
        record = self._schemas.get(schema_id)
        return self._copy_schema(record) if record else None

    def list_schemas(
        self,
        project_id: UUID,
        *,
        include_archived: bool = False,
        cursor: Optional[str] = None,
        limit: int = 50,
    ) -> Tuple[List[EvaluationSchemaRecord], Optional[str]]:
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

    def update_schema(
        self,
        schema_id: UUID,
        *,
        name: Optional[str] = None,
        archived_at: Optional[datetime] = None,
    ) -> Optional[EvaluationSchemaRecord]:
        record = self._schemas.get(schema_id)
        if record is None:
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
                raise ValueError(
                    f"Evaluation schema '{normalized_name}' already exists in project '{record.project_id}'."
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
                updated_at=self._now(),
            )
            self._schemas[schema_id] = record
        return self._copy_schema(record)

    def restore_schema(self, schema_id: UUID) -> Optional[EvaluationSchemaRecord]:
        record = self._schemas.get(schema_id)
        if record is None:
            return None
        if record.archived_at is not None:
            record = replace(record, archived_at=None, updated_at=self._now())
            self._schemas[schema_id] = record
        return self._copy_schema(record)

    def create_schema_version(
        self,
        schema_id: UUID,
        fields: Dict[str, Any],
        *,
        created_at: Optional[datetime] = None,
    ) -> EvaluationSchemaVersionRecord:
        schema = self._schemas.get(schema_id)
        if schema is None:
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

    def get_schema_version(
        self, schema_id: UUID, version: int
    ) -> Optional[EvaluationSchemaVersionRecord]:
        record = self._versions.get((schema_id, version))
        return self._copy_version(record) if record else None

    def list_schema_versions(
        self, schema_id: UUID
    ) -> List[EvaluationSchemaVersionRecord]:
        records = [
            record for (sid, _), record in self._versions.items() if sid == schema_id
        ]
        return [
            self._copy_version(record)
            for record in sorted(records, key=lambda item: item.version, reverse=True)
        ]

    def create_run(
        self,
        *,
        project_id: UUID,
        prompt_version_id: UUID,
        source: str,
        status: str,
        model: str,
        latency_ms: int,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cost_micros: int = 0,
        evaluation_schema_id: Optional[UUID] = None,
        evaluation_schema_version: Optional[int] = None,
        api_key_id: Optional[UUID] = None,
        error_code: Optional[str] = None,
        eval_scores: Optional[Dict[str, Any]] = None,
        input_variables: Optional[Dict[str, Any]] = None,
        raw_output: Any = None,
        run_id: Optional[UUID] = None,
        created_at: Optional[datetime] = None,
    ) -> RunRecord:
        if source not in self.VALID_SOURCES:
            raise ValueError(f"Invalid run source '{source}'.")
        if status not in self.VALID_STATUSES:
            raise ValueError(f"Invalid run status '{status}'.")
        if latency_ms < 0 or input_tokens < 0 or output_tokens < 0 or cost_micros < 0:
            raise ValueError("Run metrics cannot be negative.")
        if evaluation_schema_id is not None:
            schema = self._schemas.get(evaluation_schema_id)
            if schema is None:
                raise KeyError(f"Evaluation schema '{evaluation_schema_id}' not found.")
            version = evaluation_schema_version or schema.latest_version
            if (evaluation_schema_id, version) not in self._versions:
                raise KeyError(f"Evaluation schema version {version} not found.")
            evaluation_schema_version = version
        elif evaluation_schema_version is not None:
            raise ValueError("evaluation_schema_version requires evaluation_schema_id.")
        if self.prompt_repository is not None:
            prompt_version = self.prompt_repository.get_prompt_version_by_id(
                prompt_version_id
            )
            if prompt_version is None or prompt_version.project_id != project_id:
                raise KeyError(
                    f"Prompt version '{prompt_version_id}' not found in project '{project_id}'."
                )

        timestamp = created_at or self._now()
        record = RunRecord(
            id=run_id or uuid4(),
            created_at=timestamp,
            project_id=project_id,
            prompt_version_id=prompt_version_id,
            evaluation_schema_id=evaluation_schema_id,
            evaluation_schema_version=evaluation_schema_version,
            api_key_id=api_key_id,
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
        if record.id in self._runs:
            raise ValueError(f"Run '{record.id}' already exists.")
        self._runs[record.id] = record
        self._payloads[record.id] = RunPayloadRecord(
            run_id=record.id,
            created_at=timestamp,
            input_variables=self._copy(input_variables or {}),
            raw_output=self._copy(raw_output),
        )
        return self._copy_run(record)

    def get_run(self, run_id: UUID) -> Optional[RunRecord]:
        record = self._runs.get(run_id)
        return self._copy_run(record) if record else None

    def get_run_payload(
        self, run_id: UUID, *, now: Optional[datetime] = None
    ) -> Optional[RunPayloadRecord]:
        if run_id not in self._runs:
            return None
        payload = self._payloads.get(run_id)
        if payload is None:
            return None
        if self.payload_retention is not None:
            expires_at = payload.created_at + self.payload_retention
            if (now or self._now()) >= expires_at:
                raise PayloadExpiredError(f"Payload for run '{run_id}' has expired.")
        return self._copy_payload(payload)

    @staticmethod
    def _encode_cursor(created_at: datetime, run_id: UUID) -> str:
        value = json.dumps([created_at.isoformat(), str(run_id)]).encode()
        return base64.urlsafe_b64encode(value).decode().rstrip("=")

    @staticmethod
    def _decode_cursor(cursor: str) -> Tuple[datetime, UUID]:
        try:
            padded = cursor + "=" * (-len(cursor) % 4)
            created_at, run_id = json.loads(base64.urlsafe_b64decode(padded).decode())
            parsed_at = datetime.fromisoformat(created_at)
            if parsed_at.tzinfo is None or parsed_at.utcoffset() is None:
                raise ValueError("Cursor timestamp must be timezone-aware.")
            return parsed_at, UUID(run_id)
        except (ValueError, TypeError) as exc:
            raise ValueError("Invalid pagination cursor.") from exc

    def list_runs(
        self,
        project_id: UUID,
        *,
        prompt_name: Optional[str] = None,
        prompt_version_id: Optional[UUID] = None,
        status: Optional[str] = None,
        source: Optional[str] = None,
        model: Optional[str] = None,
        evaluation_schema_id: Optional[UUID] = None,
        cursor: Optional[str] = None,
        limit: int = 50,
    ) -> Tuple[List[RunRecord], Optional[str]]:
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
        if prompt_name is not None and self.prompt_repository is not None:
            records = (
                run
                for run in records
                if (
                    (
                        prompt_version := self.prompt_repository.get_prompt_version_by_id(
                            run.prompt_version_id
                        )
                    )
                    is not None
                    and prompt_version.prompt_name == prompt_name
                )
            )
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
        sorted_records = sorted(
            records, key=lambda run: (run.created_at, str(run.id)), reverse=True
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
