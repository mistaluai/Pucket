from collections.abc import Sequence
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.models.experiment import (
    FallbackType,
    PromptExperimentRecord,
    PromptExperimentVariantRecord,
)


class ExperimentRepositoryProtocol(Protocol):
    """Storage contract for prompt experiment definitions and variants."""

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
    ) -> PromptExperimentRecord: ...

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
    ) -> PromptExperimentVariantRecord: ...

    async def get_experiment(
        self, project_id: UUID, experiment_id: UUID
    ) -> PromptExperimentRecord | None: ...

    async def get_variants(
        self, project_id: UUID, experiment_id: UUID
    ) -> list[PromptExperimentVariantRecord]: ...

    async def get_variants_for_experiments(
        self,
        project_id: UUID,
        experiment_ids: Sequence[UUID],
    ) -> dict[UUID, list[PromptExperimentVariantRecord]]: ...

    async def list_experiments(
        self, project_id: UUID
    ) -> Sequence[PromptExperimentRecord]: ...

    async def set_status(
        self,
        project_id: UUID,
        experiment_id: UUID,
        status: str,
        *,
        updated_at: datetime | None = None,
    ) -> PromptExperimentRecord | None: ...
