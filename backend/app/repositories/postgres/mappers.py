from __future__ import annotations

from app.db.models import (
    ApiKey,
    EvaluationSchema,
    EvaluationSchemaVersion,
    Project,
    ProjectMember,
    Prompt,
    PromptExperiment,
    PromptExperimentVariant,
    PromptVersion,
    Run,
    RunPayload,
    Session,
    User,
)
from app.models.api_key import ApiKeyRecord
from app.models.auth import SessionRecord, UserRecord
from app.models.evaluation import (
    EvaluationSchemaRecord,
    EvaluationSchemaVersionRecord,
    RunPayloadRecord,
    RunRecord,
)
from app.models.experiment import (
    ExperimentStatus,
    FallbackType,
    PromptExperimentRecord,
    PromptExperimentVariantRecord,
)
from app.models.project import ProjectMemberRecord, ProjectRecord, ProjectRole
from app.models.prompt import PromptRecord, PromptVersionRecord
import copy
from typing import cast
from app.models.constants import ActorType


def user_to_record(row: User) -> UserRecord:
    return UserRecord(
        row.id,
        row.email,
        row.password_hash,
        row.full_name,
        row.created_at,
        row.is_active,
    )


def session_to_record(row: Session) -> SessionRecord:
    return SessionRecord(
        row.id,
        row.user_id,
        row.token_hash,
        row.created_at,
        row.expires_at,
        row.revoked_at,
    )


def api_key_to_record(row: ApiKey) -> ApiKeyRecord:
    return ApiKeyRecord(
        row.id,
        row.project_id,
        row.name,
        row.key_prefix,
        row.key_hash,
        row.created_by,
        row.created_at,
        row.last_used_at,
        row.revoked_at,
    )


def project_to_record(row: Project) -> ProjectRecord:
    return ProjectRecord(
        row.id, row.name, row.description, row.owner_id, row.created_at, row.updated_at
    )


def member_to_record(row: ProjectMember) -> ProjectMemberRecord:
    return ProjectMemberRecord(
        row.project_id, row.user_id, ProjectRole(row.role), row.joined_at
    )


def prompt_to_record(row: Prompt) -> PromptRecord:
    return PromptRecord(
        row.id,
        row.project_id,
        row.name,
        row.archived,
        row.latest_version,
        row.created_at,
        row.updated_at,
        row.archived_at,
    )


def prompt_version_to_record(
    row: PromptVersion, prompt_name: str
) -> PromptVersionRecord:
    return PromptVersionRecord(
        row.id,
        row.prompt_id,
        row.project_id,
        prompt_name,
        row.version_number,
        row.template,
        copy.deepcopy(row.config or {}),
        row.change_summary,
        row.created_by,
        row.created_at,
        cast(ActorType | None, row.created_by_type),
    )


def schema_to_record(row: EvaluationSchema) -> EvaluationSchemaRecord:
    return EvaluationSchemaRecord(
        row.id,
        row.project_id,
        row.name,
        row.latest_version,
        row.created_at,
        row.updated_at,
        row.archived_at,
    )


def schema_version_to_record(
    row: EvaluationSchemaVersion,
) -> EvaluationSchemaVersionRecord:
    return EvaluationSchemaVersionRecord(
        row.schema_id, row.version, copy.deepcopy(row.fields), row.created_at
    )


def run_to_record(row: Run) -> RunRecord:
    return RunRecord(
        row.id,
        row.created_at,
        row.project_id,
        row.prompt_version_id,
        row.experiment_id,
        row.evaluation_schema_id,
        row.evaluation_schema_version,
        row.api_key_id,
        row.source,
        row.status,
        row.error_code,
        row.model,
        row.latency_ms,
        row.input_tokens,
        row.output_tokens,
        row.cost_micros,
        copy.deepcopy(row.eval_scores) if row.eval_scores is not None else None,
        row.user_id,
    )


def payload_to_record(row: RunPayload) -> RunPayloadRecord:
    return RunPayloadRecord(
        row.run_id,
        row.created_at,
        copy.deepcopy(row.input_variables or {}),
        copy.deepcopy(row.raw_output),
    )


def experiment_to_record(
    row: PromptExperiment, prompt_name: str
) -> PromptExperimentRecord:
    return PromptExperimentRecord(
        row.id,
        row.project_id,
        row.prompt_id,
        prompt_name,
        row.name,
        cast(ExperimentStatus, row.status),
        cast(FallbackType, row.fallback_type),
        row.fallback_version_id,
        row.fallback_label,
        row.created_at,
        row.updated_at,
    )


def variant_to_record(row: PromptExperimentVariant) -> PromptExperimentVariantRecord:
    return PromptExperimentVariantRecord(
        row.id,
        row.experiment_id,
        row.prompt_version_id,
        row.version_number,
        row.key,
        row.traffic_weight,
        row.created_at,
    )
