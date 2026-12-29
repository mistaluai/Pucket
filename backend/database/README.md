# Database schema

The database schema is managed with Alembic migrations starting from the
`0001_initial_schema` baseline followed by incremental revisions (`0002`–`0007`:
`0002_pg_compat`, `0003_run_partition`, `0004_harden_schema`,
`0005_constraints_fks`, `0006_run_idempotency_keys`,
`0007_run_idem_request_hash`) applied in sequence by
`alembic upgrade head`. Do not
edit already-applied revisions; add new incremental revisions for future schema
changes.

```bash
docker compose down -v
docker compose up -d --build --force-recreate db migrate api
```

The one-shot `migrate` service runs `alembic upgrade head` before the API
starts. Normal development restarts should use `docker compose up -d`; do not
use `down -v` unless you intentionally want to destroy the local database.

The schema includes default partitions for `runs` and `run_payloads`. A
production partition manager should create monthly partitions before each
boundary and move rows out of the default partitions during maintenance.

Business requests use the PostgreSQL repositories under
`backend/app/repositories/postgres/`. The API creates one PostgreSQL Unit of
Work per dependency graph and repositories share its transaction. The mock
repositories remain available for service and router unit tests, but are not
used by the running application once its lifespan has initialized the database
session factory.
