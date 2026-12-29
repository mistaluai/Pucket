from collections.abc import Sequence
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from app.models.evaluation import (
    EvaluationSchemaRecord,
    EvaluationSchemaVersionRecord,
    RunPayloadRecord,
    RunRecord,
)

from app.models.experiment import VariantRunMetricsRecord


class EvaluationRepositoryProtocol(Protocol):
    """Storage-agnostic async repository contract for evaluation schemas and runs."""

    async def create_schema(
        self,
        project_id: UUID,
        name: str,
        fields: dict[str, Any],
        *,
        schema_id: UUID | None = None,
        created_at: datetime | None = None,
    ) -> EvaluationSchemaRecord:
        """Create an evaluation schema with initial version 1.

        Raises DuplicateEntityError if (project_id, name) already exists.
        """
        ...

    async def get_schema(
        self, project_id: UUID, schema_id: UUID
    ) -> EvaluationSchemaRecord | None:
        """Retrieve an evaluation schema scoped to project_id, or None."""
        ...

    async def list_schemas(
        self,
        project_id: UUID,
        *,
        include_archived: bool = False,
        cursor: str | None = None,
        limit: int = 50,
    ) -> tuple[list[EvaluationSchemaRecord], str | None]:
        """Return cursor-paginated schemas ordered by (created_at ASC, id ASC)."""
        ...

    async def update_schema(
        self,
        project_id: UUID,
        schema_id: UUID,
        *,
        name: str | None = None,
        archived_at: datetime | None = None,
        updated_at: datetime | None = None,
    ) -> EvaluationSchemaRecord | None:
        """Update schema name and/or idempotently set archived_at.

        Returns None if schema_id does not exist in project_id.
        Raises DuplicateEntityError if renaming collides within project_id.
        """
        ...

    async def restore_schema(
        self,
        project_id: UUID,
        schema_id: UUID,
        *,
        updated_at: datetime | None = None,
    ) -> EvaluationSchemaRecord | None:
        """Idempotently clear archived_at on a schema in project_id, or None."""
        ...

    async def create_schema_version(
        self,
        project_id: UUID,
        schema_id: UUID,
        fields: dict[str, Any],
        *,
        created_at: datetime | None = None,
    ) -> EvaluationSchemaVersionRecord:
        """Append a new immutable schema version and bump latest_version.

        Raises KeyError if the schema is missing in project_id, or ValueError
        if the schema is archived.
        """
        ...

    async def get_schema_version(
        self, project_id: UUID, schema_id: UUID, version: int
    ) -> EvaluationSchemaVersionRecord | None:
        """Retrieve a specific immutable schema version in project_id, or None."""
        ...

    async def get_latest_schema_versions(
        self, project_id: UUID, schema_ids: Sequence[UUID]
    ) -> dict[UUID, EvaluationSchemaVersionRecord]:
        """Batch-fetch the latest version record for each schema_id in project_id."""
        ...

    async def list_schema_versions(
        self, project_id: UUID, schema_id: UUID
    ) -> list[EvaluationSchemaVersionRecord]:
        """List immutable versions for schema_id ordered by version DESC."""
        ...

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
        """Persist a slim run record alongside its separate payload record.

        When idempotency_key is supplied, records (project_id, idempotency_key)
        atomically in the same transaction and raises DuplicateEntityError with
        constraint 'pk_run_idempotency_keys' if that key already exists.
        """
        ...

    async def get_run_by_idempotency_key(
        self, project_id: UUID, idempotency_key: str
    ) -> tuple[RunRecord, str | None] | None:
        """Retrieve (run, request_hash) for (project_id, idempotency_key), or None."""
        ...

    async def get_run(self, project_id: UUID, run_id: UUID) -> RunRecord | None:
        """Retrieve a slim run record scoped to project_id, or None."""
        ...

    async def get_run_payload(
        self,
        project_id: UUID,
        run_id: UUID,
    ) -> RunPayloadRecord | None:
        """Retrieve a run's payload scoped to project_id, or None."""
        ...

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
        """Return cursor-paginated runs ordered by (created_at DESC, id DESC)."""
        ...

    async def aggregate_experiment_runs(
        self,
        project_id: UUID,
        experiment_id: UUID,
    ) -> dict[UUID, VariantRunMetricsRecord]:
        """Aggregate run metrics grouped by prompt_version_id for an experiment."""
        ...
