from datetime import datetime
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.hygiene import reject_nul_bytes

ExperimentStatus = Literal["draft", "running", "paused", "completed"]
FallbackType = Literal["version", "label"]


class ExperimentVariantRequest(BaseModel):
    prompt_version_id: UUID
    key: str = Field(..., min_length=1, max_length=100)
    traffic_weight: int = Field(..., ge=0, le=100)

    @field_validator("key")
    @classmethod
    def validate_key(cls, value: str) -> str:
        reject_nul_bytes(value, "Variant key")
        value = value.strip()
        if not value:
            raise ValueError("Variant key cannot be blank")
        return value


class CreateExperimentRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    prompt_name: str = Field(..., min_length=1, max_length=100)
    variants: list[ExperimentVariantRequest] = Field(..., min_length=2)
    fallback_type: FallbackType
    fallback_version_id: Optional[UUID] = None
    fallback_label: Optional[str] = Field(default=None, max_length=100)

    @field_validator("name", "prompt_name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        reject_nul_bytes(value, "Experiment name")
        value = value.strip()
        if not value:
            raise ValueError("Value cannot be blank")
        return value

    @field_validator("fallback_label")
    @classmethod
    def validate_fallback_label(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        reject_nul_bytes(value, "Fallback label")
        value = value.strip()
        return value or None

    @model_validator(mode="after")
    def validate_fallback(self) -> "CreateExperimentRequest":
        if self.fallback_type == "version":
            if self.fallback_version_id is None or self.fallback_label is not None:
                raise ValueError("Version fallback requires fallback_version_id only")
        elif self.fallback_label is None or self.fallback_version_id is not None:
            raise ValueError("Label fallback requires fallback_label only")
        keys = [variant.key for variant in self.variants]
        versions = [variant.prompt_version_id for variant in self.variants]
        if len(set(keys)) != len(keys):
            raise ValueError("Variant keys must be unique")
        if len(set(versions)) != len(versions):
            raise ValueError("Prompt versions must be unique")
        if sum(variant.traffic_weight for variant in self.variants) != 100:
            raise ValueError("Variant traffic weights must total exactly 100")
        return self


class ExperimentVariantResponse(BaseModel):
    id: UUID
    experiment_id: UUID
    prompt_version_id: UUID
    version_number: int
    key: str
    traffic_weight: int
    created_at: datetime


class ExperimentResponse(BaseModel):
    id: UUID
    project_id: UUID
    prompt_id: UUID
    prompt_name: str
    name: str
    status: ExperimentStatus
    fallback_type: FallbackType
    fallback_version_id: Optional[UUID] = None
    fallback_label: Optional[str] = None
    variants: list[ExperimentVariantResponse]
    created_at: datetime
    updated_at: datetime


class ExperimentStatusRequest(BaseModel):
    status: ExperimentStatus


class ResolveExperimentRequest(BaseModel):
    assignment_key: str = Field(..., min_length=1, max_length=1000)

    @field_validator("assignment_key")
    @classmethod
    def validate_assignment_key(cls, value: str) -> str:
        reject_nul_bytes(value, "Assignment key")
        if not value.strip():
            raise ValueError("Assignment key cannot be blank")
        return value


class ResolvedPromptResponse(BaseModel):
    experiment_id: Optional[UUID] = None
    variant_key: Optional[str] = None
    is_fallback: bool
    fallback_source: Optional[FallbackType] = None
    prompt_version_id: UUID
    prompt_name: str
    version_number: int
    template: str
    config: dict[str, Any]
    created_at: datetime


class NumericAggregateResponse(BaseModel):
    count: int
    average: float
    minimum: float
    maximum: float


class ExperimentVariantMetricsResponse(BaseModel):
    variant_id: UUID
    variant_key: str
    prompt_version_id: UUID
    version_number: int
    run_count: int
    success_count: int
    error_count: int
    timeout_count: int
    latency_ms: NumericAggregateResponse | None = None
    input_tokens: NumericAggregateResponse | None = None
    output_tokens: NumericAggregateResponse | None = None
    cost_micros: NumericAggregateResponse | None = None
    evaluation_scores: dict[str, NumericAggregateResponse] = Field(default_factory=dict)


class ExperimentMetricsResponse(BaseModel):
    experiment_id: UUID
    variants: list[ExperimentVariantMetricsResponse]
