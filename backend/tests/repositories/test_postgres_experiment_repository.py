from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, cast

import pytest

from app.interfaces.repositories.errors import DuplicateEntityError
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.schemas.experiments import ExperimentStatusRequest
from app.schemas.labels import AssignPromptLabelRequest
from app.services.errors import ConflictError
from app.services.experiment_service import ExperimentService
from app.services.prompt_label_service import PromptLabelService
from app.services.prompt_service import PromptService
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
        listed_experiments, next_cursor = await uow.experiments.list_experiments(
            project_id
        )
        assert [item.id for item in listed_experiments] == [experiment.id]
        assert next_cursor is None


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


def _make_pausing_uow(
    inner: Any,
    prompt_locked: asyncio.Event,
    release_archive: asyncio.Event,
) -> UnitOfWorkProtocol:
    class _PausingPromptProxy:
        def __init__(self, target: Any) -> None:
            self._inner = target

        def __getattr__(self, name: str) -> Any:
            return getattr(self._inner, name)

        async def get_prompt(self, *args: Any, **kwargs: Any) -> Any:
            result = await self._inner.get_prompt(*args, **kwargs)
            prompt_locked.set()
            await asyncio.wait_for(release_archive.wait(), timeout=5.0)
            return result

    class _PausingUoW:
        def __init__(self, target: Any) -> None:
            self._inner = target

        async def __aenter__(self) -> "_PausingUoW":
            await self._inner.__aenter__()
            return self

        async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> Any:
            return await self._inner.__aexit__(exc_type, exc, tb)

        @property
        def prompts(self) -> _PausingPromptProxy:
            return _PausingPromptProxy(self._inner.prompts)

        def __getattr__(self, name: str) -> Any:
            return getattr(self._inner, name)

    return cast(UnitOfWorkProtocol, _PausingUoW(inner))


@pytest.mark.asyncio
async def test_archive_prompt_and_start_experiment_serialize_on_postgres(
    postgres_uow_factory,
):
    users = await seed_user_records(postgres_uow_factory, 1)
    (project_id,) = await seed_projects(postgres_uow_factory, users)

    async with postgres_uow_factory() as uow:
        prompt = await uow.prompts.create_prompt(project_id, "race-exp-prompt")
        v1 = await uow.prompts.create_prompt_version(
            project_id, "race-exp-prompt", "v1"
        )
        v2 = await uow.prompts.create_prompt_version(
            project_id, "race-exp-prompt", "v2"
        )
        exp = await uow.experiments.create_experiment(
            project_id=project_id,
            prompt_id=prompt.id,
            prompt_name="race-exp-prompt",
            name="race-exp",
            fallback_type="version",
            fallback_version_id=v1.id,
        )
        await uow.experiments.create_variant(
            project_id=project_id,
            experiment_id=exp.id,
            prompt_version_id=v1.id,
            version_number=1,
            key="control",
            traffic_weight=50,
        )
        await uow.experiments.create_variant(
            project_id=project_id,
            experiment_id=exp.id,
            prompt_version_id=v2.id,
            version_number=2,
            key="treatment",
            traffic_weight=50,
        )

    prompt_locked = asyncio.Event()
    release_archive = asyncio.Event()

    archive_task = asyncio.create_task(
        PromptService(
            _make_pausing_uow(postgres_uow_factory(), prompt_locked, release_archive)
        ).archive_prompt(project_id, "race-exp-prompt")
    )
    await asyncio.wait_for(prompt_locked.wait(), timeout=5.0)

    start_task = asyncio.create_task(
        ExperimentService(postgres_uow_factory()).update_status(
            project_id, exp.id, ExperimentStatusRequest(status="running")
        )
    )
    # Give session 2 time to hit the prompts row lock held by session 1.
    await asyncio.sleep(0.15)
    assert not start_task.done()

    release_archive.set()
    archived = await asyncio.wait_for(archive_task, timeout=5.0)
    assert archived.status == "archived"

    with pytest.raises(ConflictError, match="archived prompt"):
        await asyncio.wait_for(start_task, timeout=5.0)

    async with postgres_uow_factory() as uow:
        persisted_prompt = await uow.prompts.get_prompt(project_id, "race-exp-prompt")
        persisted_exp = await uow.experiments.get_experiment(project_id, exp.id)
    assert persisted_prompt is not None and persisted_prompt.archived is True
    assert persisted_exp is not None and persisted_exp.status == "draft"


@pytest.mark.asyncio
async def test_archive_prompt_and_assign_label_serialize_on_postgres(
    postgres_uow_factory,
):
    users = await seed_user_records(postgres_uow_factory, 1)
    (project_id,) = await seed_projects(postgres_uow_factory, users)

    async with postgres_uow_factory() as uow:
        await uow.prompts.create_prompt(project_id, "race-label-prompt")
        await uow.prompts.create_prompt_version(project_id, "race-label-prompt", "v1")

    prompt_locked = asyncio.Event()
    release_archive = asyncio.Event()

    archive_task = asyncio.create_task(
        PromptService(
            _make_pausing_uow(postgres_uow_factory(), prompt_locked, release_archive)
        ).archive_prompt(project_id, "race-label-prompt")
    )
    await asyncio.wait_for(prompt_locked.wait(), timeout=5.0)

    label_task = asyncio.create_task(
        PromptLabelService(postgres_uow_factory()).assign_label(
            project_id,
            "race-label-prompt",
            "production",
            AssignPromptLabelRequest(version_number=1),
        )
    )
    await asyncio.sleep(0.15)
    assert not label_task.done()

    release_archive.set()
    archived = await asyncio.wait_for(archive_task, timeout=5.0)
    assert archived.status == "archived"

    with pytest.raises(ConflictError, match="archived prompt"):
        await asyncio.wait_for(label_task, timeout=5.0)

    async with postgres_uow_factory() as uow:
        persisted_prompt = await uow.prompts.get_prompt(project_id, "race-label-prompt")
        labels = await uow.prompts.get_labels_for_prompt(
            project_id, "race-label-prompt"
        )
    assert persisted_prompt is not None and persisted_prompt.archived is True
    assert labels == {}


@pytest.mark.asyncio
async def test_composite_ownership_fks_reject_cross_project_prompt_references(
    postgres_db,
    postgres_uow_factory,
):
    from uuid import uuid4

    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    users = await seed_user_records(postgres_uow_factory, 2)
    project_id, other_project_id = await seed_projects(postgres_uow_factory, users)

    async with postgres_uow_factory() as uow:
        prompt = await uow.prompts.create_prompt(project_id, "owned-prompt")

    # Mismatched (prompt_id, project_id) on prompt_versions is rejected.
    with pytest.raises(IntegrityError):
        async with postgres_db.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO prompt_versions "
                    "(id, prompt_id, project_id, version_number, template) "
                    "VALUES (:id, :prompt_id, :project_id, 1, 'cross-project')"
                ),
                {
                    "id": uuid4(),
                    "prompt_id": prompt.id,
                    "project_id": other_project_id,
                },
            )

    # Mismatched (prompt_id, project_id) on prompt_experiments is rejected.
    with pytest.raises(IntegrityError):
        async with postgres_db.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO prompt_experiments "
                    "(id, project_id, prompt_id, name, fallback_type, fallback_label) "
                    "VALUES (:id, :project_id, :prompt_id, 'cross-exp', 'label', 'prod')"
                ),
                {
                    "id": uuid4(),
                    "project_id": other_project_id,
                    "prompt_id": prompt.id,
                },
            )


def _make_experiment_read_barrier_uow(
    inner: Any,
    on_read: asyncio.Event,
    proceed: asyncio.Event,
) -> UnitOfWorkProtocol:
    class _BarrierExperimentProxy:
        def __init__(self, target: Any) -> None:
            self._inner = target

        def __getattr__(self, name: str) -> Any:
            return getattr(self._inner, name)

        async def get_experiment(self, *args: Any, **kwargs: Any) -> Any:
            result = await self._inner.get_experiment(*args, **kwargs)
            on_read.set()
            await asyncio.wait_for(proceed.wait(), timeout=5.0)
            return result

    class _BarrierUoW:
        def __init__(self, target: Any) -> None:
            self._inner = target

        async def __aenter__(self) -> "_BarrierUoW":
            await self._inner.__aenter__()
            return self

        async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> Any:
            return await self._inner.__aexit__(exc_type, exc, tb)

        @property
        def experiments(self) -> _BarrierExperimentProxy:
            return _BarrierExperimentProxy(self._inner.experiments)

        def __getattr__(self, name: str) -> Any:
            return getattr(self._inner, name)

    return cast(UnitOfWorkProtocol, _BarrierUoW(inner))


@pytest.mark.asyncio
async def test_update_status_cas_prevents_concurrent_overwrite_on_postgres(
    postgres_uow_factory,
):
    users = await seed_user_records(postgres_uow_factory, 1)
    (project_id,) = await seed_projects(postgres_uow_factory, users)

    async with postgres_uow_factory() as uow:
        prompt = await uow.prompts.create_prompt(project_id, "cas-race-prompt")
        v1 = await uow.prompts.create_prompt_version(
            project_id, "cas-race-prompt", "v1"
        )
        v2 = await uow.prompts.create_prompt_version(
            project_id, "cas-race-prompt", "v2"
        )
        exp = await uow.experiments.create_experiment(
            project_id=project_id,
            prompt_id=prompt.id,
            prompt_name="cas-race-prompt",
            name="cas-race-exp",
            fallback_type="version",
            fallback_version_id=v1.id,
        )
        await uow.experiments.create_variant(
            project_id=project_id,
            experiment_id=exp.id,
            prompt_version_id=v1.id,
            version_number=1,
            key="control",
            traffic_weight=50,
        )
        await uow.experiments.create_variant(
            project_id=project_id,
            experiment_id=exp.id,
            prompt_version_id=v2.id,
            version_number=2,
            key="treatment",
            traffic_weight=50,
        )
        running = await uow.experiments.set_status(project_id, exp.id, "running")
        assert running is not None and running.status == "running"

    s1_read = asyncio.Event()
    s2_read = asyncio.Event()
    release_s1 = asyncio.Event()
    release_s2 = asyncio.Event()

    session1_task = asyncio.create_task(
        ExperimentService(
            _make_experiment_read_barrier_uow(
                postgres_uow_factory(), s1_read, release_s1
            )
        ).update_status(project_id, exp.id, ExperimentStatusRequest(status="completed"))
    )
    session2_task = asyncio.create_task(
        ExperimentService(
            _make_experiment_read_barrier_uow(
                postgres_uow_factory(), s2_read, release_s2
            )
        ).update_status(project_id, exp.id, ExperimentStatusRequest(status="paused"))
    )

    # Ensure both transactions read status == "running" before either calls set_status.
    await asyncio.wait_for(asyncio.gather(s1_read.wait(), s2_read.wait()), timeout=5.0)

    # Let session 1 transition running -> completed and commit first.
    release_s1.set()
    completed = await asyncio.wait_for(session1_task, timeout=5.0)
    assert completed.status == "completed"

    # Now let session 2 attempt running -> paused with expected_status="running".
    release_s2.set()
    with pytest.raises(ConflictError, match="changed concurrently"):
        await asyncio.wait_for(session2_task, timeout=5.0)

    # Fresh read confirms status remained "completed" and was never overwritten.
    async with postgres_uow_factory() as uow:
        persisted = await uow.experiments.get_experiment(project_id, exp.id)
    assert persisted is not None
    assert persisted.status == "completed"
