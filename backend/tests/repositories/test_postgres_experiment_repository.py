from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.interfaces.repositories.errors import DuplicateEntityError
from tests.repositories.postgres_test_support import seed_projects, seed_user_records

pytestmark = pytest.mark.postgres


@pytest.mark.asyncio
async def test_experiment_repository_persists_variants_scopes_queries_and_updates_status(
    postgres_uow_factory,
):
    users = await seed_user_records(postgres_uow_factory, 2)
    project_id, other_project_id = await seed_projects(postgres_uow_factory, users)
    timestamp = datetime(2026, 12, 10, 9, tzinfo=timezone.utc)

    async with postgres_uow_factory() as uow:
        prompt = await uow.prompts.create_prompt(project_id, "checkout", timestamp)
        version = await uow.prompts.create_prompt_version(
            project_id, "checkout", "Hello", created_at=timestamp
        )
        experiment = await uow.experiments.create_experiment(
            project_id=project_id,
            prompt_id=prompt.id,
            prompt_name="checkout",
            name="checkout-copy",
            fallback_type="version",
            fallback_version_id=version.id,
            created_at=timestamp,
        )
        variant = await uow.experiments.create_variant(
            project_id=project_id,
            experiment_id=experiment.id,
            prompt_version_id=version.id,
            version_number=1,
            key="control",
            traffic_weight=100,
            created_at=timestamp,
        )

    with pytest.raises(DuplicateEntityError):
        async with postgres_uow_factory() as uow:
            await uow.experiments.create_experiment(
                project_id=project_id,
                prompt_id=prompt.id,
                prompt_name="checkout",
                name="checkout-copy",
                fallback_type="version",
                fallback_version_id=version.id,
            )

    async with postgres_uow_factory() as uow:
        fetched = await uow.experiments.get_experiment(project_id, experiment.id)
        assert fetched == experiment
        assert (
            await uow.experiments.get_experiment(other_project_id, experiment.id)
            is None
        )
        assert await uow.experiments.get_variants(project_id, experiment.id) == [
            variant
        ]
        updated = await uow.experiments.set_status(
            project_id, experiment.id, "running", updated_at=timestamp
        )
        assert updated is not None
        assert updated.status == "running"
        assert [
            item.id for item in await uow.experiments.list_experiments(project_id)
        ] == [experiment.id]


@pytest.mark.asyncio
async def test_postgres_uow_rolls_back_and_closes_session(postgres_uow_factory):
    with pytest.raises(RuntimeError, match="abort postgres transaction"):
        async with postgres_uow_factory() as uow:
            await uow.auth.create_user("rollback-postgres@example.com", "hash")
            raise RuntimeError("abort postgres transaction")

    async with postgres_uow_factory() as uow:
        assert await uow.auth.get_by_email("rollback-postgres@example.com") is None
        with pytest.raises(RuntimeError, match="not reentrant"):
            async with uow:
                pass

    # __aexit__ clears the owned session and repository tuple after close.
    assert uow._session is None
    assert uow._repositories is None
    with pytest.raises(RuntimeError, match="not active"):
        await uow.commit()
