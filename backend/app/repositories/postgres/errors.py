from sqlalchemy.exc import IntegrityError

from app.interfaces.repositories.errors import DuplicateEntityError


def translate_integrity_error(exc: IntegrityError) -> DuplicateEntityError | None:
    """Translate known PostgreSQL unique violations at the repository boundary."""
    orig = getattr(exc, "orig", None)
    constraint = getattr(getattr(orig, "diag", None), "constraint_name", None)
    if not constraint or getattr(orig, "sqlstate", None) != "23505":
        return None
    mapping = {
        "uq_users_email": ("user", "email"),
        "uq_sessions_token_hash": ("session", "token_hash"),
        "uq_api_keys_key_hash": ("api_key", "key_hash"),
        "uq_api_keys_project_name_live": ("api_key", "name"),
        "project_members_pkey": ("project_member", "user_id"),
        "uq_project_members_project_id_user_id": ("project_member", "user_id"),
        "uq_prompts_project_name_live": ("prompt", "name"),
        "uq_prompt_versions_prompt_version": ("prompt_version", "version_number"),
        "uq_evaluation_schemas_project_name_live": ("evaluation_schema", "name"),
        "uq_experiments_project_name_live": ("experiment", "name"),
        "uq_experiment_variants_experiment_id_key": ("experiment_variant", "key"),
        "uq_experiment_variants_experiment_version": (
            "experiment_variant",
            "prompt_version_id",
        ),
        "runs_pkey": ("run", "id"),
        "runs_default_pkey": ("run", "id"),
        "pk_run_idempotency_keys": ("run_idempotency_key", "idempotency_key"),
    }
    if constraint not in mapping:
        return None
    entity, field = mapping[constraint]
    return DuplicateEntityError(entity=entity, field=field, constraint=constraint)
