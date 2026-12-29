# Alembic

The schema starts from the baseline revision `0001_initial_schema` and evolves
through incremental revisions applied in sequence by `alembic upgrade head`:

- `0001_initial_schema`: baseline schema (tables, indexes, constraints,
  partitioned `runs` / `run_payloads`, default partitions, triggers).
- `0002_pg_compat`: preserve repository-supplied `updated_at` timestamps and
  allow nullable `runs.eval_scores`.
- `0003_run_partition`: align `runs_default` with the nullable
  `ck_runs_scores_object` constraint.
- `0004_harden_schema`: relax `ck_runs_error_shape`, allow polymorphic
  `prompt_versions` creators, and drop duplicate prompt FK.
- `0005_constraints_fks`: align CHECK constraint names with `app/db/models.py`
  and add composite `(prompt_id, project_id)` ownership foreign keys.
- `0006_run_idempotency_keys`: add `run_idempotency_keys` table for atomic
  per-project `Idempotency-Key` deduplication on partitioned `runs`.
- `0007_run_idem_request_hash`: add nullable `request_hash` column to reject
  reused `Idempotency-Key` values with mismatched payloads.

For a clean local database reset:

```bash
docker compose down -v
docker compose up -d --build --force-recreate db migrate api
```

The one-shot `migrate` service runs `alembic upgrade head` before the API
starts. Normal development restarts should use `docker compose up -d`.
