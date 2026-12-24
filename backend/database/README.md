# Database schema

The single initial Alembic revision contains the complete database definition.
The schema is intentionally replaced as a whole while the project is
pre-release; do not edit an applied revision in a deployed environment or add
incremental revisions until the schema is stable.

```bash
docker compose down -v
docker compose up -d --build --force-recreate db migrate api
```

The one-shot `migrate` service applies Alembic before the API starts. Normal
development restarts should use `docker compose up -d`; do not use `down -v`
unless you intentionally want to destroy the local database.

The schema includes default partitions for `runs` and `run_payloads`. A
production partition manager should create monthly partitions before each
boundary and move rows out of the default partitions during maintenance.
