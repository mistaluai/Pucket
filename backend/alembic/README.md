# Alembic

The project currently has one initial revision, `0001_initial_schema`.
It contains the complete replacement schema.

For a clean local database replacement:

```bash
docker compose down -v
docker compose up -d --build --force-recreate db migrate api
```

The one-shot `migrate` service applies Alembic before the API starts. Normal
development restarts should use `docker compose up -d`.
