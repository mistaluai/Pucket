from collections.abc import Callable
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest

from app.interfaces.repositories.errors import DuplicateEntityError
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.repositories.mock.experiment_mock_repository import MockExperimentRepository
from app.repositories.mock.prompt_mock_repository import MockPromptRepository
from app.repositories.mock.unit_of_work import MockUnitOfWork

UowFactory = Callable[[], UnitOfWorkProtocol]


class ExperimentRepositoryContractTests:
    """Storage-agnostic contract tests for ExperimentRepositoryProtocol + UnitOfWork.

    Subclasses provide ``uow_factory``, ``project_id``, and ``other_project_id``
    fixtures so the exact same suite runs against Mock and PostgreSQL backends.
    """

    @pytest.mark.asyncio
    async def test_create_get_list_and_isolate_experiments_and_variants(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
        other_project_id: UUID,
    ) -> None:
        t1 = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)

        async with uow_factory() as uow:
            prompt = await uow.prompts.create_prompt(
                project_id, "checkout", created_at=t1
            )
            v1 = await uow.prompts.create_prompt_version(
                project_id, "checkout", "Template v1", created_at=t1
            )
            v2 = await uow.prompts.create_prompt_version(
                project_id, "checkout", "Template v2", created_at=t1
            )
            foreign_prompt = await uow.prompts.create_prompt(
                other_project_id, "checkout", created_at=t1
            )
            foreign_v1 = await uow.prompts.create_prompt_version(
                other_project_id, "checkout", "Foreign v1", created_at=t1
            )

            exp1 = await uow.experiments.create_experiment(
                project_id=project_id,
                prompt_id=prompt.id,
                prompt_name="checkout",
                name="exp-alpha",
                fallback_type="version",
                fallback_version_id=v1.id,
                created_at=t1,
            )
            var_a = await uow.experiments.create_variant(
                project_id=project_id,
                experiment_id=exp1.id,
                prompt_version_id=v1.id,
                version_number=1,
                key="control",
                traffic_weight=50,
                created_at=t1,
            )
            var_b = await uow.experiments.create_variant(
                project_id=project_id,
                experiment_id=exp1.id,
                prompt_version_id=v2.id,
                version_number=2,
                key="treatment",
                traffic_weight=50,
                created_at=t2,
            )
            exp2 = await uow.experiments.create_experiment(
                project_id=project_id,
                prompt_id=prompt.id,
                prompt_name="checkout",
                name="exp-beta",
                fallback_type="label",
                fallback_label="production",
                created_at=t2,
            )
            foreign_exp = await uow.experiments.create_experiment(
                project_id=other_project_id,
                prompt_id=foreign_prompt.id,
                prompt_name="checkout",
                name="exp-alpha",
                fallback_type="version",
                fallback_version_id=foreign_v1.id,
                created_at=t1,
            )

        assert exp1.status == "draft"
        assert exp1.prompt_name == "checkout"
        assert foreign_exp.id != exp1.id

        async with uow_factory() as uow:
            assert await uow.experiments.get_experiment(project_id, exp1.id) == exp1
            assert (
                await uow.experiments.get_experiment(other_project_id, exp1.id) is None
            )
            assert await uow.experiments.get_experiment(project_id, uuid4()) is None

            listed, listed_cursor = await uow.experiments.list_experiments(project_id)
            assert [item.id for item in listed] == [exp1.id, exp2.id]
            assert listed_cursor is None

            ep1, ec1 = await uow.experiments.list_experiments(project_id, limit=1)
            assert [item.id for item in ep1] == [exp1.id]
            assert ec1 is not None
            ep2, ec2 = await uow.experiments.list_experiments(
                project_id, cursor=ec1, limit=1
            )
            assert [item.id for item in ep2] == [exp2.id]
            assert ec2 is None

            assert await uow.experiments.get_variants(project_id, exp1.id) == [
                var_a,
                var_b,
            ]
            assert await uow.experiments.get_variants(other_project_id, exp1.id) == []
            assert await uow.experiments.get_variants(project_id, uuid4()) == []

            assert (
                await uow.experiments.get_variants_for_experiments(project_id, []) == {}
            )
            batched = await uow.experiments.get_variants_for_experiments(
                project_id, [exp1.id, exp2.id, foreign_exp.id, uuid4()]
            )
            assert batched.get(exp1.id) == [var_a, var_b]
            assert batched.get(exp2.id, []) == []
            assert foreign_exp.id not in batched

    @pytest.mark.asyncio
    async def test_duplicate_experiment_and_variant_constraints_and_status_updates(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
        other_project_id: UUID,
    ) -> None:
        t1 = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)

        async with uow_factory() as uow:
            prompt = await uow.prompts.create_prompt(
                project_id, "pricing", created_at=t1
            )
            v1 = await uow.prompts.create_prompt_version(
                project_id, "pricing", "v1", created_at=t1
            )
            v2 = await uow.prompts.create_prompt_version(
                project_id, "pricing", "v2", created_at=t1
            )
            exp = await uow.experiments.create_experiment(
                project_id=project_id,
                prompt_id=prompt.id,
                prompt_name="pricing",
                name="pricing-test",
                fallback_type="version",
                fallback_version_id=v1.id,
                created_at=t1,
            )
            await uow.experiments.create_variant(
                project_id=project_id,
                experiment_id=exp.id,
                prompt_version_id=v1.id,
                version_number=1,
                key="control",
                traffic_weight=50,
                created_at=t1,
            )

        # Duplicate experiment name in same project
        with pytest.raises(DuplicateEntityError):
            async with uow_factory() as uow:
                await uow.experiments.create_experiment(
                    project_id=project_id,
                    prompt_id=prompt.id,
                    prompt_name="pricing",
                    name="pricing-test",
                    fallback_type="version",
                    fallback_version_id=v1.id,
                )

        # Duplicate variant key in same experiment
        with pytest.raises(DuplicateEntityError):
            async with uow_factory() as uow:
                await uow.experiments.create_variant(
                    project_id=project_id,
                    experiment_id=exp.id,
                    prompt_version_id=v2.id,
                    version_number=2,
                    key="control",
                    traffic_weight=50,
                )

        # Duplicate prompt_version_id in same experiment
        with pytest.raises(DuplicateEntityError):
            async with uow_factory() as uow:
                await uow.experiments.create_variant(
                    project_id=project_id,
                    experiment_id=exp.id,
                    prompt_version_id=v1.id,
                    version_number=1,
                    key="treatment",
                    traffic_weight=50,
                )

        # Cross-project create_variant is rejected
        with pytest.raises(KeyError):
            async with uow_factory() as uow:
                await uow.experiments.create_variant(
                    project_id=other_project_id,
                    experiment_id=exp.id,
                    prompt_version_id=v2.id,
                    version_number=2,
                    key="treatment",
                    traffic_weight=50,
                )

        # Status updates respect project scoping
        async with uow_factory() as uow:
            assert (
                await uow.experiments.set_status(
                    other_project_id, exp.id, "running", updated_at=t2
                )
                is None
            )
            assert (
                await uow.experiments.set_status(
                    project_id, uuid4(), "running", updated_at=t2
                )
                is None
            )
            updated = await uow.experiments.set_status(
                project_id, exp.id, "running", updated_at=t2
            )

        assert updated is not None
        assert updated.status == "running"
        assert updated.updated_at == t2

    @pytest.mark.asyncio
    async def test_uow_rolls_back_experiment_and_variant_writes_on_exception(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
    ) -> None:
        t1 = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)

        async with uow_factory() as uow:
            prompt = await uow.prompts.create_prompt(
                project_id, "rollback-exp", created_at=t1
            )
            v1 = await uow.prompts.create_prompt_version(
                project_id, "rollback-exp", "v1", created_at=t1
            )
            baseline = await uow.experiments.create_experiment(
                project_id=project_id,
                prompt_id=prompt.id,
                prompt_name="rollback-exp",
                name="baseline-exp",
                fallback_type="version",
                fallback_version_id=v1.id,
                created_at=t1,
            )

        with pytest.raises(RuntimeError, match="abort experiment transaction"):
            async with uow_factory() as uow:
                ephemeral = await uow.experiments.create_experiment(
                    project_id=project_id,
                    prompt_id=prompt.id,
                    prompt_name="rollback-exp",
                    name="ephemeral-exp",
                    fallback_type="version",
                    fallback_version_id=v1.id,
                )
                await uow.experiments.create_variant(
                    project_id=project_id,
                    experiment_id=ephemeral.id,
                    prompt_version_id=v1.id,
                    version_number=1,
                    key="control",
                    traffic_weight=100,
                )
                await uow.experiments.set_status(project_id, baseline.id, "running")
                raise RuntimeError("abort experiment transaction")

        async with uow_factory() as uow:
            experiments, _ = await uow.experiments.list_experiments(project_id)
            persisted = await uow.experiments.get_experiment(project_id, baseline.id)

        assert [item.id for item in experiments] == [baseline.id]
        assert persisted is not None
        assert persisted.status == "draft"

    @pytest.mark.asyncio
    async def test_set_status_cas_and_active_experiment_predicates(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
        other_project_id: UUID,
    ) -> None:
        t1 = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)

        async with uow_factory() as uow:
            prompt = await uow.prompts.create_prompt(
                project_id, "predicate-prompt", created_at=t1
            )
            other_prompt = await uow.prompts.create_prompt(
                project_id, "other-prompt", created_at=t1
            )
            v1 = await uow.prompts.create_prompt_version(
                project_id, "predicate-prompt", "v1", created_at=t1
            )
            exp = await uow.experiments.create_experiment(
                project_id=project_id,
                prompt_id=prompt.id,
                prompt_name="predicate-prompt",
                name="fallback-exp",
                fallback_type="label",
                fallback_label="stable",
                created_at=t1,
            )

        # Draft: not running, but IS an active experiment using fallback label 'stable'
        async with uow_factory() as uow:
            assert (
                await uow.experiments.has_running_experiment(project_id, prompt.id)
                is False
            )
            assert (
                await uow.experiments.has_active_experiment_with_fallback_label(
                    project_id, prompt.id, "stable"
                )
                is True
            )
            assert (
                await uow.experiments.has_active_experiment_with_fallback_label(
                    project_id, prompt.id, "other-label"
                )
                is False
            )
            assert (
                await uow.experiments.has_active_experiment_with_fallback_label(
                    project_id, other_prompt.id, "stable"
                )
                is False
            )
            assert (
                await uow.experiments.has_active_experiment_with_fallback_label(
                    other_project_id, prompt.id, "stable"
                )
                is False
            )

            # CAS mismatch returns None without mutating
            assert (
                await uow.experiments.set_status(
                    project_id,
                    exp.id,
                    "running",
                    expected_status="paused",
                    updated_at=t2,
                )
                is None
            )
            unchanged = await uow.experiments.get_experiment(project_id, exp.id)
            assert unchanged is not None
            assert unchanged.status == "draft"

            # CAS match transitions to running
            running = await uow.experiments.set_status(
                project_id,
                exp.id,
                "running",
                expected_status="draft",
                updated_at=t2,
            )
            assert running is not None
            assert running.status == "running"
            assert (
                await uow.experiments.has_running_experiment(project_id, prompt.id)
                is True
            )
            assert (
                await uow.experiments.has_running_experiment(
                    other_project_id, prompt.id
                )
                is False
            )
            assert (
                await uow.experiments.has_running_experiment(
                    project_id, other_prompt.id
                )
                is False
            )

        # Transition to completed clears both predicates
        async with uow_factory() as uow:
            await uow.experiments.set_status(
                project_id,
                exp.id,
                "completed",
                expected_status="running",
                updated_at=t2,
            )
            assert (
                await uow.experiments.has_running_experiment(project_id, prompt.id)
                is False
            )
            assert (
                await uow.experiments.has_active_experiment_with_fallback_label(
                    project_id, prompt.id, "stable"
                )
                is False
            )

            # Version fallback experiment does not match label predicate
            await uow.experiments.create_experiment(
                project_id=project_id,
                prompt_id=prompt.id,
                prompt_name="predicate-prompt",
                name="version-fallback-exp",
                fallback_type="version",
                fallback_version_id=v1.id,
                created_at=t2,
            )
            assert (
                await uow.experiments.has_active_experiment_with_fallback_label(
                    project_id, prompt.id, "stable"
                )
                is False
            )


class TestMockExperimentRepositoryContract(ExperimentRepositoryContractTests):
    """Run the shared Experiment repository contract suite against MockExperimentRepository."""

    @pytest.fixture()
    def uow_factory(self) -> UowFactory:
        prompt_repo = MockPromptRepository()
        exp_repo = MockExperimentRepository(prompt_repository=prompt_repo)
        return lambda: MockUnitOfWork(prompts=prompt_repo, experiments=exp_repo)

    @pytest.fixture()
    def project_id(self) -> UUID:
        return uuid4()

    @pytest.fixture()
    def other_project_id(self) -> UUID:
        return uuid4()
