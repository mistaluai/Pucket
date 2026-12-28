from datetime import datetime
import math
from typing import Any, Dict, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator
from app.models.constants import (
    MAX_EVAL_SCORES_BYTES,
    MAX_EVAL_SCORE_MAGNITUDE,
    MAX_INPUT_VARIABLES_BYTES,
    MAX_RAW_OUTPUT_BYTES,
    MAX_SCHEMA_FIELDS_BYTES,
    PG_BIGINT_MAX,
    PG_INTEGER_MAX,
)
from app.schemas.hygiene import reject_nul_bytes, validate_json_value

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
        reject_nul_bytes(value, "Schema name")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Schema name cannot be blank")
        return cleaned

    @field_validator("fields")
    @classmethod
    def validate_fields(cls, value: Dict[str, Any]) -> Dict[str, Any]:
        return validate_json_value(
            value, field_name="Schema fields", max_bytes=MAX_SCHEMA_FIELDS_BYTES
        )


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
        reject_nul_bytes(value, "Schema name")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Schema name cannot be blank")
        return cleaned

    @field_validator("fields")
    @classmethod
    def validate_fields(
        cls, value: Optional[Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        if value is None:
            return None
        return validate_json_value(
            value, field_name="Schema fields", max_bytes=MAX_SCHEMA_FIELDS_BYTES
        )

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "UpdateEvaluationSchemaRequest":
        if self.name is None and self.fields is None:
            raise ValueError("At least one of 'name' or 'fields' must be provided")
        return self


class EvaluationSchemaResponse(BaseModel):
    id: UUID
    project_id: UUID
    name: str
    latest_version: int
    fields: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
    archived_at: Optional[datetime] = None


class ArchiveEvaluationSchemaResponse(BaseModel):
    status: Literal["archived"] = "archived"
    project_id: UUID
    schema_id: UUID
    archived_at: datetime


# --- Runs & Payloads ---


class CreateRunRequest(BaseModel):
    prompt_version_id: UUID = Field(
        ..., examples=["66666666-6666-6666-6666-666666666601"]
    )
    experiment_id: Optional[UUID] = None
    source: RunSource
    status: RunStatus
    model: str = Field(..., min_length=1, max_length=100, examples=["gpt-4.1"])
    latency_ms: int = Field(..., ge=0, le=PG_INTEGER_MAX)
    input_tokens: int = Field(default=0, ge=0, le=PG_INTEGER_MAX)
    output_tokens: int = Field(default=0, ge=0, le=PG_INTEGER_MAX)
    cost_micros: int = Field(default=0, ge=0, le=PG_BIGINT_MAX)
    evaluation_schema_id: Optional[UUID] = None
    evaluation_schema_version: Optional[int] = Field(
        default=None, ge=1, le=PG_INTEGER_MAX
    )
    api_key_id: Optional[UUID] = None
    error_code: Optional[str] = Field(default=None, max_length=100)
    eval_scores: Optional[Dict[str, Any]] = None
    input_variables: Dict[str, Any] = Field(default_factory=dict)
    raw_output: Any = None

    @field_validator("model")
    @classmethod
    def strip_non_blank(cls, value: str) -> str:
        reject_nul_bytes(value, "Field")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank")
        return cleaned

    @field_validator("error_code")
    @classmethod
    def validate_error_code(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        reject_nul_bytes(value, "Error code")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Error code cannot be blank.")
        return cleaned

    @field_validator("eval_scores")
    @classmethod
    def validate_eval_scores(
        cls, value: Optional[Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        if value is None:
            return None
        if any(not isinstance(key, str) or not key.strip() for key in value):
            raise ValueError("Evaluation score names must be non-blank strings.")
        for score in value.values():
            if (
                not isinstance(score, bool)
                and isinstance(score, (int, float))
                and (isinstance(score, int) or math.isfinite(score))
                and abs(score) > MAX_EVAL_SCORE_MAGNITUDE
            ):
                raise ValueError(
                    "Evaluation score magnitude exceeds supported numeric range."
                )
        return validate_json_value(
            value, field_name="Evaluation scores", max_bytes=MAX_EVAL_SCORES_BYTES
        )

    @field_validator("input_variables")
    @classmethod
    def validate_input_variables(cls, value: Dict[str, Any]) -> Dict[str, Any]:
        return validate_json_value(
            value, field_name="Input variables", max_bytes=MAX_INPUT_VARIABLES_BYTES
        )

    @field_validator("raw_output")
    @classmethod
    def validate_raw_output(cls, value: Any) -> Any:
        if value is None:
            return None
        return validate_json_value(
            value, field_name="Raw output", max_bytes=MAX_RAW_OUTPUT_BYTES
        )

    @model_validator(mode="after")
    def validate_evaluation_schema_dependencies(self) -> "CreateRunRequest":
        if self.status == "success" and self.error_code is not None:
            raise ValueError("error_code cannot be set when status is 'success'")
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
    project_id: UUID
    prompt_version_id: UUID
    experiment_id: Optional[UUID] = None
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
