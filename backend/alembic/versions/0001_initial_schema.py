"""Create the initial Pelt database schema.

Revision ID: 0001_initial_schema
Revises:
"""

from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None

SCHEMA_SQL = r"""-- Pelt relational schema
-- PostgreSQL 15+
--
-- IDs are supplied by the application and are expected to be UUIDv7.  In
-- particular, run IDs are not generated with gen_random_uuid(): their time
-- ordering is part of the hot-table/indexing strategy.

CREATE EXTENSION IF NOT EXISTS citext;

-- ---------------------------------------------------------------------------
-- Authentication and projects
-- ---------------------------------------------------------------------------

CREATE TABLE users (
    id            UUID PRIMARY KEY,
    email         CITEXT NOT NULL,
    password_hash TEXT NOT NULL,
    full_name     TEXT NULL,
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_users_email UNIQUE (email),
    CONSTRAINT ck_users_email_not_blank CHECK (length(btrim(email::TEXT)) > 3),
    CONSTRAINT ck_users_password_hash_not_blank CHECK (length(password_hash) > 0)
);

CREATE TABLE sessions (
    id          UUID PRIMARY KEY,
    user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash  TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at  TIMESTAMPTZ NOT NULL,
    revoked_at  TIMESTAMPTZ NULL,
    CONSTRAINT uq_sessions_token_hash UNIQUE (token_hash),
    CONSTRAINT ck_sessions_expiry CHECK (expires_at > created_at),
    CONSTRAINT ck_sessions_revoked_after_creation CHECK
        (revoked_at IS NULL OR revoked_at >= created_at)
);

CREATE INDEX ix_sessions_user_id ON sessions (user_id);
CREATE INDEX ix_sessions_active_expiry ON sessions (expires_at)
    WHERE revoked_at IS NULL;

CREATE TABLE projects (
    id          UUID PRIMARY KEY,
    name        TEXT NOT NULL,
    description TEXT NULL,
    owner_id    UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at   TIMESTAMPTZ NULL,
    CONSTRAINT ck_projects_name_not_blank CHECK (length(btrim(name)) > 0),
    CONSTRAINT ck_projects_deleted_after_creation CHECK
        (deleted_at IS NULL OR deleted_at >= created_at)
);

CREATE INDEX ix_projects_owner_id ON projects (owner_id);

CREATE TABLE project_members (
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id    UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role       TEXT NOT NULL CHECK (role IN ('owner', 'collaborator')),
    joined_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (project_id, user_id)
);

CREATE INDEX ix_project_members_user_id ON project_members (user_id, project_id);

-- The owner is also represented in project_members by the application.  This
-- constraint is enforced by the project-creation transaction, because a
-- normal CHECK constraint cannot inspect another table.

-- API keys are stored as hashes; the raw credential is returned only once.
CREATE TABLE api_keys (
    id           UUID PRIMARY KEY,
    project_id   UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name         TEXT NOT NULL,
    key_prefix   TEXT NOT NULL,
    key_hash     TEXT NOT NULL,
    created_by   UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_used_at TIMESTAMPTZ NULL,
    revoked_at   TIMESTAMPTZ NULL,
    CONSTRAINT uq_api_keys_key_hash UNIQUE (key_hash),
    CONSTRAINT ck_api_keys_name_not_blank CHECK (length(btrim(name)) > 0),
    CONSTRAINT ck_api_keys_prefix_not_blank CHECK (length(key_prefix) > 0),
    CONSTRAINT ck_api_keys_revoked_after_creation CHECK
        (revoked_at IS NULL OR revoked_at >= created_at)
);

CREATE UNIQUE INDEX uq_api_keys_project_name_live
    ON api_keys (project_id, name)
    WHERE revoked_at IS NULL;

CREATE INDEX ix_api_keys_project_active ON api_keys (project_id, created_at)
    WHERE revoked_at IS NULL;

-- ---------------------------------------------------------------------------
-- Prompts, immutable versions, and labels
-- ---------------------------------------------------------------------------

CREATE TABLE prompts (
    id             UUID PRIMARY KEY,
    project_id     UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name           TEXT NOT NULL,
    archived       BOOLEAN NOT NULL DEFAULT FALSE,
    latest_version INTEGER NOT NULL DEFAULT 0,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    archived_at    TIMESTAMPTZ NULL,
    deleted_at     TIMESTAMPTZ NULL,
    CONSTRAINT ck_prompts_name_not_blank CHECK (length(btrim(name)) > 0),
    CONSTRAINT ck_prompts_latest_version_nonnegative CHECK (latest_version >= 0),
    CONSTRAINT ck_prompts_archive_state CHECK
        ((archived = FALSE AND archived_at IS NULL) OR
         (archived = TRUE AND archived_at IS NOT NULL)),
    CONSTRAINT ck_prompts_deleted_after_creation CHECK
        (deleted_at IS NULL OR deleted_at >= created_at)
);

CREATE INDEX ix_prompts_project_active ON prompts (project_id, created_at, id)
    WHERE archived = FALSE AND deleted_at IS NULL;
CREATE UNIQUE INDEX uq_prompts_project_name_live
    ON prompts (project_id, name)
    WHERE deleted_at IS NULL;

CREATE TABLE prompt_versions (
    id              UUID PRIMARY KEY,
    prompt_id       UUID NOT NULL REFERENCES prompts(id) ON DELETE CASCADE,
    project_id      UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    version_number  INTEGER NOT NULL,
    template        TEXT NOT NULL,
    config          JSONB NOT NULL DEFAULT '{}',
    change_summary  TEXT NULL,
    created_by      UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    created_by_type TEXT NOT NULL DEFAULT 'user'
        CHECK (created_by_type IN ('user', 'api_key', 'agent', 'worker')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_prompt_versions_prompt_version UNIQUE (prompt_id, version_number),
    CONSTRAINT uq_prompt_versions_prompt_id UNIQUE (prompt_id, id),
    CONSTRAINT uq_prompt_versions_id_project UNIQUE (id, project_id),
    CONSTRAINT uq_prompt_versions_id_version UNIQUE (id, version_number),
    CONSTRAINT ck_prompt_versions_number_positive CHECK (version_number > 0),
    CONSTRAINT ck_prompt_versions_template_not_blank CHECK (length(template) > 0),
    CONSTRAINT ck_prompt_versions_creator_user CHECK
        (created_by IS NULL OR created_by_type = 'user'),
    CONSTRAINT fk_prompt_versions_prompt_project
        FOREIGN KEY (prompt_id) REFERENCES prompts(id) ON DELETE CASCADE
);

CREATE INDEX ix_prompt_versions_project_created
    ON prompt_versions (project_id, created_at, id);

CREATE TABLE prompt_labels (
    prompt_id      UUID NOT NULL REFERENCES prompts(id) ON DELETE CASCADE,
    label_value    TEXT NOT NULL,
    version_number INTEGER NOT NULL,
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (prompt_id, label_value),
    CONSTRAINT uq_prompt_labels_prompt_version_label
        UNIQUE (prompt_id, version_number, label_value),
    CONSTRAINT ck_prompt_labels_value_not_blank CHECK (length(btrim(label_value)) > 0),
    CONSTRAINT ck_prompt_labels_version_positive CHECK (version_number > 0),
    CONSTRAINT fk_prompt_labels_prompt_version
        FOREIGN KEY (prompt_id, version_number)
        REFERENCES prompt_versions (prompt_id, version_number)
        ON DELETE RESTRICT
);

CREATE INDEX ix_prompt_labels_label ON prompt_labels (label_value, prompt_id);

-- ---------------------------------------------------------------------------
-- Evaluation schemas and immutable schema versions
-- ---------------------------------------------------------------------------

CREATE TABLE evaluation_schemas (
    id             UUID PRIMARY KEY,
    project_id     UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name           TEXT NOT NULL,
    latest_version INTEGER NOT NULL DEFAULT 1,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    archived_at    TIMESTAMPTZ NULL,
    deleted_at     TIMESTAMPTZ NULL,
    CONSTRAINT ck_evaluation_schemas_name_not_blank CHECK (length(btrim(name)) > 0),
    CONSTRAINT ck_evaluation_schemas_latest_version_positive CHECK (latest_version > 0)
);

CREATE INDEX ix_evaluation_schemas_project_active
    ON evaluation_schemas (project_id, created_at, id)
    WHERE archived_at IS NULL AND deleted_at IS NULL;
CREATE UNIQUE INDEX uq_evaluation_schemas_project_name_live
    ON evaluation_schemas (project_id, name)
    WHERE deleted_at IS NULL;

CREATE TABLE evaluation_schema_versions (
    schema_id   UUID NOT NULL REFERENCES evaluation_schemas(id) ON DELETE CASCADE,
    version     INTEGER NOT NULL,
    fields      JSONB NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (schema_id, version),
    CONSTRAINT ck_evaluation_schema_versions_version_positive CHECK (version > 0),
    CONSTRAINT ck_evaluation_schema_versions_fields_object CHECK
        (jsonb_typeof(fields) = 'object')
);

-- ---------------------------------------------------------------------------
-- Prompt experiments and immutable variants
-- ---------------------------------------------------------------------------

CREATE TABLE prompt_experiments (
    id                  UUID PRIMARY KEY,
    project_id          UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    prompt_id           UUID NOT NULL REFERENCES prompts(id) ON DELETE RESTRICT,
    name                TEXT NOT NULL,
    status              TEXT NOT NULL DEFAULT 'draft'
                        CHECK (status IN ('draft', 'running', 'paused', 'completed')),
    fallback_type       TEXT NOT NULL CHECK (fallback_type IN ('version', 'label')),
    fallback_version_id UUID NULL,
    fallback_label      TEXT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at          TIMESTAMPTZ NULL,
    CONSTRAINT uq_experiments_id_prompt UNIQUE (id, prompt_id),
    CONSTRAINT ck_experiments_name_not_blank CHECK (length(btrim(name)) > 0),
    CONSTRAINT ck_experiments_fallback_shape CHECK
        ((fallback_type = 'version' AND fallback_version_id IS NOT NULL AND fallback_label IS NULL) OR
         (fallback_type = 'label' AND fallback_version_id IS NULL AND fallback_label IS NOT NULL AND
          length(btrim(fallback_label)) > 0)),
    CONSTRAINT fk_experiments_fallback_prompt_version
        FOREIGN KEY (prompt_id, fallback_version_id)
        REFERENCES prompt_versions (prompt_id, id) ON DELETE RESTRICT
);

CREATE INDEX ix_experiments_project_status
    ON prompt_experiments (project_id, status, created_at);
CREATE UNIQUE INDEX uq_experiments_project_name_live
    ON prompt_experiments (project_id, name)
    WHERE deleted_at IS NULL;

CREATE TABLE prompt_experiment_variants (
    id                UUID PRIMARY KEY,
    experiment_id     UUID NOT NULL,
    prompt_id         UUID NOT NULL,
    prompt_version_id UUID NOT NULL,
    version_number    INTEGER NOT NULL,
    key               TEXT NOT NULL,
    traffic_weight    INTEGER NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_experiment_variants_experiment_id_key UNIQUE (experiment_id, key),
    CONSTRAINT uq_experiment_variants_experiment_version UNIQUE (experiment_id, prompt_version_id),
    CONSTRAINT ck_experiment_variants_key_not_blank CHECK (length(btrim(key)) > 0),
    CONSTRAINT ck_experiment_variants_version_positive CHECK (version_number > 0),
    CONSTRAINT ck_experiment_variants_weight CHECK (traffic_weight >= 0 AND traffic_weight <= 100),
    CONSTRAINT fk_experiment_variants_experiment_prompt
        FOREIGN KEY (experiment_id, prompt_id)
        REFERENCES prompt_experiments (id, prompt_id) ON DELETE CASCADE,
    CONSTRAINT fk_experiment_variants_prompt_version_number
        FOREIGN KEY (prompt_id, prompt_version_id)
        REFERENCES prompt_versions (prompt_id, id)
        ON DELETE RESTRICT
);

CREATE INDEX ix_experiment_variants_experiment ON prompt_experiment_variants (experiment_id);

-- ---------------------------------------------------------------------------
-- Runs: hot metrics and separately retained payloads
-- ---------------------------------------------------------------------------

CREATE TABLE runs (
    id                         UUID NOT NULL,
    created_at                 TIMESTAMPTZ NOT NULL,
    project_id                 UUID NOT NULL, -- validated at ingestion; append-only event data
    prompt_version_id          UUID NOT NULL, -- validated at ingestion; append-only event data
    experiment_id              UUID NULL,
    evaluation_schema_id       UUID NULL,
    evaluation_schema_version  INTEGER NULL,
    api_key_id                 UUID NULL,
    user_id                    UUID NULL,     -- authenticated playground actor
    source                     TEXT NOT NULL CHECK (source IN ('playground', 'sdk')),
    status                     TEXT NOT NULL CHECK (status IN ('success', 'error', 'timeout')),
    error_code                 TEXT NULL,
    model                      TEXT NOT NULL,
    latency_ms                 INTEGER NOT NULL,
    input_tokens               INTEGER NOT NULL DEFAULT 0,
    output_tokens              INTEGER NOT NULL DEFAULT 0,
    cost_micros                BIGINT NOT NULL DEFAULT 0,
    eval_scores                JSONB NULL,
    PRIMARY KEY (id, created_at),
    CONSTRAINT ck_runs_schema_pair CHECK
        ((evaluation_schema_id IS NULL AND evaluation_schema_version IS NULL) OR
         (evaluation_schema_id IS NOT NULL AND evaluation_schema_version IS NOT NULL)),
    CONSTRAINT ck_runs_latency_nonnegative CHECK (latency_ms >= 0),
    CONSTRAINT ck_runs_tokens_nonnegative CHECK (input_tokens >= 0 AND output_tokens >= 0),
    CONSTRAINT ck_runs_cost_nonnegative CHECK (cost_micros >= 0),
    CONSTRAINT ck_runs_scores_object CHECK (eval_scores IS NULL OR jsonb_typeof(eval_scores) = 'object'),
    CONSTRAINT ck_runs_error_shape CHECK
        ((status = 'success' AND error_code IS NULL) OR
         (status IN ('error', 'timeout') AND error_code IS NOT NULL))
) PARTITION BY RANGE (created_at);

CREATE INDEX ix_runs_project_created
    ON runs (project_id, created_at DESC, id DESC);
CREATE INDEX ix_runs_project_prompt_created
    ON runs (project_id, prompt_version_id, created_at DESC, id DESC);
CREATE INDEX ix_runs_project_experiment_created
    ON runs (project_id, experiment_id, created_at DESC, id DESC)
    WHERE experiment_id IS NOT NULL;
CREATE INDEX ix_runs_project_errors
    ON runs (project_id, created_at DESC, id DESC)
    WHERE status <> 'success';

CREATE TABLE run_payloads (
    run_id           UUID NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL,
    input_variables  JSONB NOT NULL DEFAULT '{}',
    raw_output       JSONB NULL,
    PRIMARY KEY (run_id, created_at),
    CONSTRAINT ck_run_payloads_input_object CHECK (jsonb_typeof(input_variables) = 'object')
) PARTITION BY RANGE (created_at);

-- Create one partition per retention window.  Example only; production DDL
-- should be generated by the partition manager before each boundary.
--
-- CREATE TABLE runs_2026_12 PARTITION OF runs
--     FOR VALUES FROM ('2026-12-01T00:00:00Z') TO ('2027-01-01T00:00:00Z');
-- CREATE TABLE run_payloads_2026_12 PARTITION OF run_payloads
--     FOR VALUES FROM ('2026-12-01T00:00:00Z') TO ('2027-01-01T00:00:00Z');

-- Safety net for deployments that have not yet provisioned their next
-- time-range partition.  The partition manager should create monthly
-- partitions ahead of time; rows in these defaults can then be moved into
-- the appropriate month during maintenance.
CREATE TABLE runs_default PARTITION OF runs DEFAULT;
CREATE TABLE run_payloads_default PARTITION OF run_payloads DEFAULT;

-- Keep mutable timestamps correct even when callers use SQLAlchemy Core or
-- direct SQL instead of the ORM's onupdate hook.
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_projects_updated_at
BEFORE UPDATE ON projects FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER trg_prompts_updated_at
BEFORE UPDATE ON prompts FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER trg_evaluation_schemas_updated_at
BEFORE UPDATE ON evaluation_schemas FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER trg_prompt_experiments_updated_at
BEFORE UPDATE ON prompt_experiments FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER trg_prompt_labels_updated_at
BEFORE UPDATE ON prompt_labels FOR EACH ROW EXECUTE FUNCTION set_updated_at();

"""


def upgrade() -> None:
    op.get_bind().exec_driver_sql(SCHEMA_SQL)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS run_payloads CASCADE")
    op.execute("DROP TABLE IF EXISTS runs CASCADE")
    op.execute("DROP TABLE IF EXISTS prompt_experiment_variants CASCADE")
    op.execute("DROP TABLE IF EXISTS prompt_experiments CASCADE")
    op.execute("DROP TABLE IF EXISTS evaluation_schema_versions CASCADE")
    op.execute("DROP TABLE IF EXISTS evaluation_schemas CASCADE")
    op.execute("DROP TABLE IF EXISTS prompt_labels CASCADE")
    op.execute("DROP TABLE IF EXISTS prompt_versions CASCADE")
    op.execute("DROP TABLE IF EXISTS prompts CASCADE")
    op.execute("DROP TABLE IF EXISTS api_keys CASCADE")
    op.execute("DROP TABLE IF EXISTS project_members CASCADE")
    op.execute("DROP TABLE IF EXISTS projects CASCADE")
    op.execute("DROP TABLE IF EXISTS sessions CASCADE")
    op.execute("DROP TABLE IF EXISTS users CASCADE")
    op.execute("DROP EXTENSION IF EXISTS citext")

