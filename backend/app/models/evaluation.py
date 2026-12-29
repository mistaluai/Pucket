from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Optional
from uuid import UUID


@dataclass(frozen=True)
class EvaluationSchemaRecord:
    id: UUID
    project_id: UUID
    name: str
    latest_version: int
    created_at: datetime
    updated_at: datetime
    archived_at: Optional[datetime] = None


@dataclass(frozen=True)
class EvaluationSchemaVersionRecord:
    schema_id: UUID
    version: int
    fields: Dict[str, Any]
    created_at: datetime


@dataclass(frozen=True)
class RunRecord:
    id: UUID
    created_at: datetime
    project_id: UUID
    prompt_version_id: UUID
    experiment_id: Optional[UUID]
    evaluation_schema_id: Optional[UUID]
    evaluation_schema_version: Optional[int]
    api_key_id: Optional[UUID]
    source: str
    status: str
    error_code: Optional[str]
    model: str
    latency_ms: int
    input_tokens: int
    output_tokens: int
    cost_micros: int
    eval_scores: Optional[Dict[str, Any]]
    user_id: Optional[UUID] = None


@dataclass(frozen=True)
class RunPayloadRecord:
    run_id: UUID
    created_at: datetime
    input_variables: Dict[str, Any]
    raw_output: Any
