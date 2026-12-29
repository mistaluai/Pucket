from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    PrimaryKeyConstraint,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

UUID_TYPE = PGUUID(as_uuid=True)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),
        CheckConstraint(
            "length(btrim(email::TEXT)) > 3", name="ck_users_email_not_blank"
        ),
        CheckConstraint(
            "length(password_hash) > 0", name="ck_users_password_hash_not_blank"
        ),
    )

    id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    email: Mapped[str] = mapped_column(CITEXT, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    full_name: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    sessions: Mapped[list[Session]] = relationship(back_populates="user")


class Session(Base):
    __tablename__ = "sessions"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_sessions_token_hash"),
        CheckConstraint("expires_at > created_at", name="ck_sessions_expiry"),
        CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= created_at",
            name="ck_sessions_revoked_after_creation",
        ),
        Index("ix_sessions_user_id", "user_id"),
        Index(
            "ix_sessions_active_expiry",
            "expires_at",
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(back_populates="sessions")


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint("length(btrim(name)) > 0", name="ck_projects_name_not_blank"),
        CheckConstraint(
            "deleted_at IS NULL OR deleted_at >= created_at",
            name="ck_projects_deleted_after_creation",
        ),
        Index("ix_projects_owner_id", "owner_id"),
    )

    id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    members: Mapped[list[ProjectMember]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class ProjectMember(Base):
    __tablename__ = "project_members"
    __table_args__ = (
        CheckConstraint(
            "role IN ('owner', 'collaborator')", name="ck_project_members_role"
        ),
        Index("ix_project_members_user_id", "user_id", "project_id"),
    )

    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(Text, nullable=False)
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    project: Mapped[Project] = relationship(back_populates="members")
    user: Mapped[User] = relationship()


class ApiKey(Base):
    __tablename__ = "api_keys"
    __table_args__ = (
        UniqueConstraint("key_hash", name="uq_api_keys_key_hash"),
        CheckConstraint("length(btrim(name)) > 0", name="ck_api_keys_name_not_blank"),
        CheckConstraint("length(key_prefix) > 0", name="ck_api_keys_prefix_not_blank"),
        CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= created_at",
            name="ck_api_keys_revoked_after_creation",
        ),
        Index(
            "uq_api_keys_project_name_live",
            "project_id",
            "name",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
        Index(
            "ix_api_keys_project_active",
            "project_id",
            "created_at",
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    key_prefix: Mapped[str] = mapped_column(Text, nullable=False)
    key_hash: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Prompt(Base):
    __tablename__ = "prompts"
    __table_args__ = (
        UniqueConstraint("id", "project_id", name="uq_prompts_id_project"),
        CheckConstraint("length(btrim(name)) > 0", name="ck_prompts_name_not_blank"),
        CheckConstraint(
            "latest_version >= 0", name="ck_prompts_latest_version_nonnegative"
        ),
        CheckConstraint(
            "(archived = false AND archived_at IS NULL) OR (archived = true AND archived_at IS NOT NULL)",
            name="ck_prompts_archive_state",
        ),
        CheckConstraint(
            "deleted_at IS NULL OR deleted_at >= created_at",
            name="ck_prompts_deleted_after_creation",
        ),
        Index(
            "ix_prompts_project_active",
            "project_id",
            "created_at",
            "id",
            postgresql_where=text("archived = false AND deleted_at IS NULL"),
        ),
        Index(
            "uq_prompts_project_name_live",
            "project_id",
            "name",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    archived: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    latest_version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PromptVersion(Base):
    __tablename__ = "prompt_versions"
    __table_args__ = (
        UniqueConstraint(
            "prompt_id", "version_number", name="uq_prompt_versions_prompt_version"
        ),
        UniqueConstraint("prompt_id", "id", name="uq_prompt_versions_prompt_id"),
        UniqueConstraint("id", "project_id", name="uq_prompt_versions_id_project"),
        UniqueConstraint("id", "version_number", name="uq_prompt_versions_id_version"),
        ForeignKeyConstraint(
            ("prompt_id", "project_id"),
            ("prompts.id", "prompts.project_id"),
            name="fk_prompt_versions_prompt_id_project_id",
            ondelete="CASCADE",
        ),
        Index("ix_prompt_versions_project_created", "project_id", "created_at", "id"),
        CheckConstraint(
            "version_number > 0", name="ck_prompt_versions_number_positive"
        ),
        CheckConstraint(
            "length(template) > 0", name="ck_prompt_versions_template_not_blank"
        ),
        CheckConstraint(
            "created_by_type IS NULL OR created_by_type IN ('user', 'api_key', 'agent', 'worker')",
            name="ck_prompt_versions_creator_type",
        ),
        CheckConstraint(
            "(created_by IS NULL) = (created_by_type IS NULL)",
            name="ck_prompt_versions_creator_pair",
        ),
    )

    id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    prompt_id: Mapped[UUID] = mapped_column(
        ForeignKey("prompts.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    template: Mapped[str] = mapped_column(Text, nullable=False)
    config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    change_summary: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    created_by_type: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class PromptLabel(Base):
    __tablename__ = "prompt_labels"
    __table_args__ = (
        ForeignKeyConstraint(
            ("prompt_id", "version_number"),
            ("prompt_versions.prompt_id", "prompt_versions.version_number"),
            name="fk_prompt_labels_prompt_version",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "prompt_id",
            "version_number",
            "label_value",
            name="uq_prompt_labels_prompt_version_label",
        ),
        CheckConstraint(
            "length(btrim(label_value)) > 0", name="ck_prompt_labels_value_not_blank"
        ),
        CheckConstraint("version_number > 0", name="ck_prompt_labels_version_positive"),
        Index("ix_prompt_labels_label", "label_value", "prompt_id"),
    )

    prompt_id: Mapped[UUID] = mapped_column(
        ForeignKey("prompts.id", ondelete="CASCADE"), primary_key=True
    )
    label_value: Mapped[str] = mapped_column(Text, primary_key=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class EvaluationSchema(Base):
    __tablename__ = "evaluation_schemas"
    __table_args__ = (
        CheckConstraint(
            "length(btrim(name)) > 0", name="ck_evaluation_schemas_name_not_blank"
        ),
        CheckConstraint(
            "latest_version > 0", name="ck_evaluation_schemas_latest_version_positive"
        ),
        Index(
            "ix_evaluation_schemas_project_active",
            "project_id",
            "created_at",
            "id",
            postgresql_where=text("archived_at IS NULL AND deleted_at IS NULL"),
        ),
        Index(
            "uq_evaluation_schemas_project_name_live",
            "project_id",
            "name",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    latest_version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EvaluationSchemaVersion(Base):
    __tablename__ = "evaluation_schema_versions"
    __table_args__ = (
        CheckConstraint(
            "version > 0", name="ck_evaluation_schema_versions_version_positive"
        ),
        CheckConstraint(
            "jsonb_typeof(fields) = 'object'",
            name="ck_evaluation_schema_versions_fields_object",
        ),
    )

    schema_id: Mapped[UUID] = mapped_column(
        ForeignKey("evaluation_schemas.id", ondelete="CASCADE"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    fields: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class PromptExperiment(Base):
    __tablename__ = "prompt_experiments"
    __table_args__ = (
        UniqueConstraint("id", "prompt_id", name="uq_experiments_id_prompt"),
        CheckConstraint(
            "length(btrim(name)) > 0", name="ck_experiments_name_not_blank"
        ),
        CheckConstraint(
            "status IN ('draft', 'running', 'paused', 'completed')",
            name="ck_prompt_experiments_status",
        ),
        CheckConstraint(
            "fallback_type IN ('version', 'label')",
            name="ck_prompt_experiments_fallback_type",
        ),
        CheckConstraint(
            "(fallback_type = 'version' AND fallback_version_id IS NOT NULL AND fallback_label IS NULL) OR "
            "(fallback_type = 'label' AND fallback_version_id IS NULL AND fallback_label IS NOT NULL AND length(btrim(fallback_label)) > 0)",
            name="ck_experiments_fallback_shape",
        ),
        Index(
            "uq_experiments_project_name_live",
            "project_id",
            "name",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        ForeignKeyConstraint(
            ("prompt_id", "project_id"),
            ("prompts.id", "prompts.project_id"),
            name="fk_prompt_experiments_prompt_id_project_id",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ("prompt_id", "fallback_version_id"),
            ("prompt_versions.prompt_id", "prompt_versions.id"),
            name="fk_experiments_fallback_prompt_version",
            ondelete="RESTRICT",
        ),
        Index("ix_experiments_project_status", "project_id", "status", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    prompt_id: Mapped[UUID] = mapped_column(
        ForeignKey("prompts.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'draft'")
    )
    fallback_type: Mapped[str] = mapped_column(Text, nullable=False)
    fallback_version_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    fallback_label: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PromptExperimentVariant(Base):
    __tablename__ = "prompt_experiment_variants"
    __table_args__ = (
        UniqueConstraint(
            "experiment_id", "key", name="uq_experiment_variants_experiment_id_key"
        ),
        UniqueConstraint(
            "experiment_id",
            "prompt_version_id",
            name="uq_experiment_variants_experiment_version",
        ),
        CheckConstraint(
            "length(btrim(key)) > 0", name="ck_experiment_variants_key_not_blank"
        ),
        CheckConstraint(
            "version_number > 0", name="ck_experiment_variants_version_positive"
        ),
        CheckConstraint(
            "traffic_weight >= 0 AND traffic_weight <= 100",
            name="ck_experiment_variants_weight",
        ),
        ForeignKeyConstraint(
            ("experiment_id", "prompt_id"),
            ("prompt_experiments.id", "prompt_experiments.prompt_id"),
            name="fk_experiment_variants_experiment_prompt",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ("prompt_id", "prompt_version_id"),
            ("prompt_versions.prompt_id", "prompt_versions.id"),
            name="fk_experiment_variants_prompt_version_number",
            ondelete="RESTRICT",
        ),
        Index("ix_experiment_variants_experiment", "experiment_id"),
    )

    id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    experiment_id: Mapped[UUID] = mapped_column(UUID_TYPE, nullable=False)
    prompt_id: Mapped[UUID] = mapped_column(UUID_TYPE, nullable=False)
    prompt_version_id: Mapped[UUID] = mapped_column(UUID_TYPE, nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    key: Mapped[str] = mapped_column(Text, nullable=False)
    traffic_weight: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (
        PrimaryKeyConstraint("id", "created_at"),
        CheckConstraint("source IN ('playground', 'sdk')", name="ck_runs_source"),
        CheckConstraint(
            "status IN ('success', 'error', 'timeout')", name="ck_runs_status"
        ),
        CheckConstraint(
            "(evaluation_schema_id IS NULL) = (evaluation_schema_version IS NULL)",
            name="ck_runs_schema_pair",
        ),
        CheckConstraint("latency_ms >= 0", name="ck_runs_latency_nonnegative"),
        CheckConstraint(
            "input_tokens >= 0 AND output_tokens >= 0",
            name="ck_runs_tokens_nonnegative",
        ),
        CheckConstraint("cost_micros >= 0", name="ck_runs_cost_nonnegative"),
        CheckConstraint(
            "eval_scores IS NULL OR jsonb_typeof(eval_scores) = 'object'",
            name="ck_runs_scores_object",
        ),
        CheckConstraint(
            "(status = 'success' AND error_code IS NULL) OR "
            "(status IN ('error', 'timeout') AND (error_code IS NULL OR length(btrim(error_code)) > 0))",
            name="ck_runs_error_shape",
        ),
        Index(
            "ix_runs_project_created",
            "project_id",
            text("created_at DESC"),
            text("id DESC"),
        ),
        Index(
            "ix_runs_project_prompt_created",
            "project_id",
            "prompt_version_id",
            text("created_at DESC"),
            text("id DESC"),
        ),
        Index(
            "ix_runs_project_experiment_created",
            "project_id",
            "experiment_id",
            text("created_at DESC"),
            text("id DESC"),
            postgresql_where=text("experiment_id IS NOT NULL"),
        ),
        Index(
            "ix_runs_project_errors",
            "project_id",
            text("created_at DESC"),
            text("id DESC"),
            postgresql_where=text("status <> 'success'"),
        ),
        {"postgresql_partition_by": "RANGE (created_at)"},
    )

    id: Mapped[UUID] = mapped_column(UUID_TYPE)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    project_id: Mapped[UUID] = mapped_column(UUID_TYPE, nullable=False)
    prompt_version_id: Mapped[UUID] = mapped_column(UUID_TYPE, nullable=False)
    experiment_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    evaluation_schema_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    evaluation_schema_version: Mapped[int | None] = mapped_column(Integer)
    api_key_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    user_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    error_code: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text, nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    input_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    output_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    cost_micros: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    eval_scores: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))


class RunPayload(Base):
    __tablename__ = "run_payloads"
    __table_args__ = (
        PrimaryKeyConstraint("run_id", "created_at"),
        CheckConstraint(
            "jsonb_typeof(input_variables) = 'object'",
            name="ck_run_payloads_input_object",
        ),
        {"postgresql_partition_by": "RANGE (created_at)"},
    )

    run_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    input_variables: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    raw_output: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True))


class RunIdempotencyKey(Base):
    __tablename__ = "run_idempotency_keys"
    __table_args__ = (
        PrimaryKeyConstraint(
            "project_id",
            "idempotency_key",
            name="pk_run_idempotency_keys",
        ),
        CheckConstraint(
            "length(btrim(idempotency_key)) > 0",
            name="ck_run_idempotency_keys_not_blank",
        ),
        CheckConstraint(
            "length(idempotency_key) <= 128",
            name="ck_run_idempotency_keys_length",
        ),
        Index("ix_run_idempotency_keys_created_at", "created_at"),
    )

    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False)
    run_id: Mapped[UUID] = mapped_column(UUID_TYPE, nullable=False)
    run_created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    request_hash: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
