"""In-memory prompt experiment definitions used by the mock application."""

from __future__ import annotations

from collections.abc import Sequence
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any, cast
from uuid import UUID, uuid4

from app.interfaces.repositories.errors import DuplicateEntityError
from app.models.experiment import (
    ExperimentStatus,
    FallbackType,
    PromptExperimentRecord,
    PromptExperimentVariantRecord,
)
from app.repositories.cursor import decode_cursor, encode_cursor
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID
from app.repositories.mock.prompt_mock_repository import (
    SEED_REVIEWER_PROMPT_ID,
    SEED_REVIEWER_V1_ID,
    SEED_REVIEWER_V2_ID,
    MockPromptRepository,
)

SEED_EXPERIMENT_ID = UUID("55555555-5555-5555-5555-555555555551")
SEED_CONTROL_VARIANT_ID = UUID("55555555-5555-5555-5555-555555555552")
SEED_TREATMENT_VARIANT_ID = UUID("55555555-5555-5555-5555-555555555553")


class MockExperimentRepository:
    """Shared in-memory repository for experiments and their variants."""

    def __init__(self, prompt_repository: MockPromptRepository) -> None:
        self.prompt_repository = prompt_repository
        self._experiments: dict[UUID, PromptExperimentRecord] = {}
        self._variants: dict[UUID, list[PromptExperimentVariantRecord]] = {}
        self._names: dict[tuple[UUID, str], UUID] = {}
        self._seed_data()

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def _copy_experiment(record: PromptExperimentRecord) -> PromptExperimentRecord:
        return replace(record)

    @staticmethod
    def _copy_variant(
        record: PromptExperimentVariantRecord,
    ) -> PromptExperimentVariantRecord:
        return replace(record)

    def reset(self) -> None:
        self._experiments.clear()
        self._variants.clear()
        self._names.clear()
        self._seed_data()

    def snapshot_state(self) -> dict[str, Any]:
        return deepcopy(
            {
                "experiments": self._experiments,
                "variants": self._variants,
                "names": self._names,
            }
        )

    def restore_state(self, snapshot: dict[str, Any]) -> None:
        restored = deepcopy(snapshot)
        self._experiments = restored["experiments"]
        self._variants = restored["variants"]
        self._names = restored["names"]

    def _seed_data(self) -> None:
        now = datetime(2026, 12, 10, tzinfo=timezone.utc)
        self._experiments[SEED_EXPERIMENT_ID] = PromptExperimentRecord(
            id=SEED_EXPERIMENT_ID,
            project_id=SEED_PROJECT_ID,
            prompt_id=SEED_REVIEWER_PROMPT_ID,
            prompt_name="code-reviewer",
            name="code-reviewer-instructions",
            status="running",
            fallback_type="version",
            fallback_version_id=SEED_REVIEWER_V1_ID,
            fallback_label=None,
            created_at=now,
            updated_at=now,
        )
        self._names[(SEED_PROJECT_ID, "code-reviewer-instructions")] = (
            SEED_EXPERIMENT_ID
        )
        self._variants[SEED_EXPERIMENT_ID] = [
            PromptExperimentVariantRecord(
                id=SEED_CONTROL_VARIANT_ID,
                experiment_id=SEED_EXPERIMENT_ID,
                prompt_version_id=SEED_REVIEWER_V1_ID,
                version_number=1,
                key="control",
                traffic_weight=50,
                created_at=now,
            ),
            PromptExperimentVariantRecord(
                id=SEED_TREATMENT_VARIANT_ID,
                experiment_id=SEED_EXPERIMENT_ID,
                prompt_version_id=SEED_REVIEWER_V2_ID,
                version_number=2,
                key="treatment",
                traffic_weight=50,
                created_at=now,
            ),
        ]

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
        if (project_id, name) in self._names:
            raise DuplicateEntityError(
                f"Experiment '{name}' already exists in project '{project_id}'.",
                entity="experiment",
                field="name",
                value=name,
                constraint="uq_experiments_project_id_name",
            )
        timestamp = created_at or self._now()
        record = PromptExperimentRecord(
            id=experiment_id or uuid4(),
            project_id=project_id,
            prompt_id=prompt_id,
            prompt_name=prompt_name,
            name=name,
            status="draft",
            fallback_type=fallback_type,
            fallback_version_id=fallback_version_id,
            fallback_label=fallback_label,
            created_at=timestamp,
            updated_at=timestamp,
        )
        self._experiments[record.id] = record
        self._variants[record.id] = []
        self._names[(project_id, name)] = record.id
        return self._copy_experiment(record)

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
        experiment = self._experiments.get(experiment_id)
        if experiment is None or experiment.project_id != project_id:
            raise KeyError(
                f"Experiment '{experiment_id}' not found in project '{project_id}'."
            )
        variants = self._variants[experiment_id]
        if any(variant.key == key for variant in variants):
            raise DuplicateEntityError(
                f"Variant key '{key}' already exists in experiment '{experiment_id}'.",
                entity="experiment_variant",
                field="key",
                value=key,
                constraint="uq_experiment_variants_experiment_id_key",
            )
        if any(variant.prompt_version_id == prompt_version_id for variant in variants):
            raise DuplicateEntityError(
                f"Prompt version '{prompt_version_id}' already exists in experiment '{experiment_id}'.",
                entity="experiment_variant",
                field="prompt_version_id",
                value=str(prompt_version_id),
                constraint="uq_experiment_variants_experiment_version",
            )
        timestamp = created_at or self._now()
        record = PromptExperimentVariantRecord(
            id=variant_id or uuid4(),
            experiment_id=experiment_id,
            prompt_version_id=prompt_version_id,
            version_number=version_number,
            key=key,
            traffic_weight=traffic_weight,
            created_at=timestamp,
        )
        variants.append(record)
        return self._copy_variant(record)

    async def get_experiment(
        self, project_id: UUID, experiment_id: UUID
    ) -> PromptExperimentRecord | None:
        record = self._experiments.get(experiment_id)
        if record is None or record.project_id != project_id:
            return None
        return self._copy_experiment(record)

    async def get_variants(
        self, project_id: UUID, experiment_id: UUID
    ) -> list[PromptExperimentVariantRecord]:
        if await self.get_experiment(project_id, experiment_id) is None:
            return []
        variants = [
            self._copy_variant(variant)
            for variant in self._variants.get(experiment_id, [])
        ]
        variants.sort(key=lambda variant: (variant.created_at, variant.id))
        return variants

    async def get_variants_for_experiments(
        self,
        project_id: UUID,
        experiment_ids: Sequence[UUID],
    ) -> dict[UUID, list[PromptExperimentVariantRecord]]:
        if not experiment_ids:
            return {}
        result: dict[UUID, list[PromptExperimentVariantRecord]] = {}
        for exp_id in experiment_ids:
            experiment = self._experiments.get(exp_id)
            if experiment is None or experiment.project_id != project_id:
                continue
            variants = [
                self._copy_variant(variant)
                for variant in self._variants.get(exp_id, [])
            ]
            variants.sort(key=lambda variant: (variant.created_at, variant.id))
            result[exp_id] = variants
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
        records = [
            self._copy_experiment(record)
            for record in self._experiments.values()
            if record.project_id == project_id
        ]
        records.sort(key=lambda record: (record.created_at, record.id))
        if cursor is not None:
            cursor_ts, cursor_id = decode_cursor(cursor)
            records = [
                record
                for record in records
                if (record.created_at, record.id) > (cursor_ts, cursor_id)
            ]
        has_more = len(records) > limit
        page = records[:limit]
        next_cursor = (
            encode_cursor(page[-1].created_at, page[-1].id) if has_more else None
        )
        return page, next_cursor

    async def has_running_experiment(self, project_id: UUID, prompt_id: UUID) -> bool:
        return any(
            record.project_id == project_id
            and record.prompt_id == prompt_id
            and record.status == "running"
            for record in self._experiments.values()
        )

    async def has_active_experiment_with_fallback_label(
        self, project_id: UUID, prompt_id: UUID, label_value: str
    ) -> bool:
        return any(
            record.project_id == project_id
            and record.prompt_id == prompt_id
            and record.status != "completed"
            and record.fallback_type == "label"
            and record.fallback_label == label_value
            for record in self._experiments.values()
        )

    async def set_status(
        self,
        project_id: UUID,
        experiment_id: UUID,
        status: str,
        *,
        expected_status: str | None = None,
        updated_at: datetime | None = None,
    ) -> PromptExperimentRecord | None:
        record = await self.get_experiment(project_id, experiment_id)
        if record is None:
            return None
        if expected_status is not None and record.status != expected_status:
            return None
        updated = replace(
            record,
            status=cast(ExperimentStatus, status),
            updated_at=updated_at or self._now(),
        )
        self._experiments[experiment_id] = updated
        return self._copy_experiment(updated)
