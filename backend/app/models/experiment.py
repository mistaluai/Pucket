from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal
from uuid import UUID

ExperimentStatus = Literal["draft", "running", "paused", "completed"]
FallbackType = Literal["version", "label"]


@dataclass(frozen=True)
class PromptExperimentRecord:
    """An experiment definition scoped to one prompt."""

    id: UUID
    project_id: UUID
    prompt_id: UUID
    prompt_name: str
    name: str
    status: ExperimentStatus
    fallback_type: FallbackType
    fallback_version_id: UUID | None
    fallback_label: str | None
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        if self.fallback_type == "version":
            if self.fallback_version_id is None or self.fallback_label is not None:
                raise ValueError(
                    "Version fallback requires fallback_version_id and forbids fallback_label."
                )
        elif self.fallback_label is None or self.fallback_version_id is not None:
            raise ValueError(
                "Label fallback requires fallback_label and forbids fallback_version_id."
            )


@dataclass(frozen=True)
class PromptExperimentVariantRecord:
    """An immutable prompt-version variant and its percentage allocation."""

    id: UUID
    experiment_id: UUID
    prompt_version_id: UUID
    version_number: int
    key: str
    traffic_weight: int
    created_at: datetime


@dataclass(frozen=True)
class NumericAggregateRecord:
    """Descriptive numeric statistics computed across runs."""

    count: int
    average: float
    minimum: float
    maximum: float


@dataclass(frozen=True)
class VariantRunMetricsRecord:
    """Aggregated run metrics for one prompt_version_id within an experiment."""

    prompt_version_id: UUID
    run_count: int
    success_count: int
    error_count: int
    timeout_count: int
    latency_ms: NumericAggregateRecord | None = None
    input_tokens: NumericAggregateRecord | None = None
    output_tokens: NumericAggregateRecord | None = None
    cost_micros: NumericAggregateRecord | None = None
    evaluation_scores: dict[str, NumericAggregateRecord] = field(default_factory=dict)
