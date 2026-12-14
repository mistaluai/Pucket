from datetime import datetime
from typing import Any, Dict, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

RunSource = Literal["playground", "sdk"]
RunStatus = Literal["success", "error", "timeout"]


# --- Evaluation Schemas ---


class CreateEvaluationSchemaRequest(BaseModel):
    name: str = Field(
        ...,
        min_length=1,
        max_length=100,
        examples=["quality-review"],
    )
    fields: Dict[str, Any] = Field(
        ...,
        description="JSON schema definition describing the evaluation score fields",
    )

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Schema name cannot be blank")
        return cleaned


class UpdateEvaluationSchemaRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    fields: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Updated fields definition (creates a new immutable version internally)",
    )

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Schema name cannot be blank")
        return cleaned

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "UpdateEvaluationSchemaRequest":
        if self.name is None and self.fields is None:
            raise ValueError("At least one of 'name' or 'fields' must be provided")
        return self


class EvaluationSchemaResponse(BaseModel):
    id: UUID
    project_id: str
    name: str
    latest_version: int
    fields: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
    archived_at: Optional[datetime] = None


class ArchiveEvaluationSchemaResponse(BaseModel):
    status: Literal["archived"] = "archived"
    project_id: str
    schema_id: UUID
    archived_at: datetime


# --- Runs & Payloads ---


class CreateRunRequest(BaseModel):
    prompt_version_id: str = Field(..., min_length=1, examples=["version-welcome-001"])
    source: RunSource
    status: RunStatus
    model: str = Field(..., min_length=1, max_length=100, examples=["gpt-4.1"])
    latency_ms: int = Field(..., ge=0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cost_micros: int = Field(default=0, ge=0)
    evaluation_schema_id: Optional[UUID] = None
    evaluation_schema_version: Optional[int] = Field(default=None, ge=1)
    api_key_id: Optional[UUID] = None
    error_code: Optional[str] = Field(default=None, max_length=100)
    eval_scores: Optional[Dict[str, Any]] = None
    input_variables: Dict[str, Any] = Field(default_factory=dict)
    raw_output: Any = None

    @field_validator("prompt_version_id", "model")
    @classmethod
    def strip_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank")
        return cleaned

    @model_validator(mode="after")
    def validate_evaluation_schema_dependencies(self) -> "CreateRunRequest":
        if self.evaluation_schema_id is None:
            if self.evaluation_schema_version is not None:
                raise ValueError(
                    "evaluation_schema_version requires evaluation_schema_id"
                )
            if self.eval_scores is not None:
                raise ValueError("eval_scores requires evaluation_schema_id")
        return self


class RunResponse(BaseModel):
    id: UUID
    created_at: datetime
    project_id: str
    prompt_version_id: str
    evaluation_schema_id: Optional[UUID] = None
    evaluation_schema_version: Optional[int] = None
    api_key_id: Optional[UUID] = None
    source: RunSource
    status: RunStatus
    error_code: Optional[str] = None
    model: str
    latency_ms: int
    input_tokens: int
    output_tokens: int
    cost_micros: int
    eval_scores: Optional[Dict[str, Any]] = None


class RunPayloadResponse(BaseModel):
    run_id: UUID
    created_at: datetime
    input_variables: Dict[str, Any] = Field(default_factory=dict)
    raw_output: Any = None
