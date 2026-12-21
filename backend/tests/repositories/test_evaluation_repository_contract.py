from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from app.interfaces.repositories.errors import DuplicateEntityError
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.repositories.mock.evaluation_mock_repository import MockEvaluationRepository
from app.repositories.mock.prompt_mock_repository import MockPromptRepository
from app.repositories.mock.unit_of_work import MockUnitOfWork

UowFactory = Callable[[], UnitOfWorkProtocol]


class EvaluationRepositoryContractTests:
    """Storage-agnostic contract tests for EvaluationRepositoryProtocol + UnitOfWork.

    Subclasses provide ``uow_factory``, ``project_id``, and ``other_project_id``
    fixtures so the exact same suite runs against Mock and PostgreSQL backends.
    """

    # --- Schemas CRUD, Isolation, Ordering & Cursor Pagination ---

    @pytest.mark.asyncio
    async def test_create_get_and_list_schemas_with_isolation_ordering_and_cursor(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
        other_project_id: UUID,
    ) -> None:
        t1 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
        t3 = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)

        async with uow_factory() as uow:
            s_t2_a = await uow.evaluations.create_schema(
                project_id, "schema-b", {"v": 1}, created_at=t2
            )
            s_t1 = await uow.evaluations.create_schema(
                project_id, "  schema-a  ", {"v": 1}, created_at=t1
            )
            s_t2_b = await uow.evaluations.create_schema(
                project_id, "schema-c", {"v": 1}, created_at=t2
            )
            s_archived = await uow.evaluations.create_schema(
                project_id, "schema-archived", {"v": 1}, created_at=t3
            )
            await uow.evaluations.update_schema(
                project_id, s_archived.id, archived_at=t3, updated_at=t3
            )
            s_foreign = await uow.evaluations.create_schema(
                other_project_id, "schema-a", {"v": 1}, created_at=t1
            )

        assert s_t1.name == "schema-a"
        assert s_t1.latest_version == 1
        assert s_foreign.id != s_t1.id

        with pytest.raises(DuplicateEntityError):
            async with uow_factory() as uow:
                await uow.evaluations.create_schema(project_id, "  schema-a  ", {})

        async with uow_factory() as uow:
            assert await uow.evaluations.get_schema(project_id, s_t1.id) == s_t1
            assert await uow.evaluations.get_schema(other_project_id, s_t1.id) is None
            assert await uow.evaluations.get_schema(project_id, uuid4()) is None

            page1, cursor1 = await uow.evaluations.list_schemas(
                project_id, include_archived=False, limit=2
            )
            page2, cursor2 = await uow.evaluations.list_schemas(
                project_id, include_archived=False, cursor=cursor1, limit=2
            )
            all_schemas, all_cursor = await uow.evaluations.list_schemas(
                project_id, include_archived=True, limit=10
            )

        expected_t2_order = sorted(
            [s_t2_a, s_t2_b], key=lambda item: (item.created_at, str(item.id))
        )
        expected_active_ids = [
            s_t1.id,
            expected_t2_order[0].id,
            expected_t2_order[1].id,
        ]
        assert cursor1 is not None
        assert cursor2 is None
        assert [s.id for s in page1 + page2] == expected_active_ids
        assert all_cursor is None
        assert [s.id for s in all_schemas] == [*expected_active_ids, s_archived.id]

        with pytest.raises(ValueError):
            async with uow_factory() as uow:
                await uow.evaluations.list_schemas(project_id, cursor="bad-cursor!")

    # --- Schema Versions, Immutability, Batching, Archive & Restore ---

    @pytest.mark.asyncio
    async def test_schema_versions_batching_immutability_archive_and_restore(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
        other_project_id: UUID,
    ) -> None:
        t1 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc)
        t3 = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)
        t4 = datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc)

        v1_fields = {"properties": {"score": {"type": "number"}}}
        v2_fields = {
            "properties": {"score": {"type": "integer"}, "note": {"type": "string"}}
        }

        async with uow_factory() as uow:
            schema_a = await uow.evaluations.create_schema(
                project_id, "quality", v1_fields, created_at=t1
            )
            schema_b = await uow.evaluations.create_schema(
                project_id, "safety", {"flag": True}, created_at=t1
            )
            foreign = await uow.evaluations.create_schema(
                other_project_id, "foreign", {"foreign": True}, created_at=t1
            )
            # Mutating caller dict must not leak into stored v1
            v1_fields["properties"]["mutated"] = {"type": "boolean"}

            v2 = await uow.evaluations.create_schema_version(
                project_id, schema_a.id, v2_fields, created_at=t2
            )
            v2_fields["properties"]["mutated"] = {"type": "boolean"}

        assert v2.version == 2

        with pytest.raises(DuplicateEntityError):
            async with uow_factory() as uow:
                await uow.evaluations.update_schema(
                    project_id, schema_b.id, name="quality", updated_at=t2
                )

        async with uow_factory() as uow:
            assert (
                await uow.evaluations.update_schema(
                    other_project_id, schema_a.id, name="cross-tenant"
                )
                is None
            )
            fetched_v1 = await uow.evaluations.get_schema_version(
                project_id, schema_a.id, 1
            )
            cross_v1 = await uow.evaluations.get_schema_version(
                other_project_id, schema_a.id, 1
            )
            versions = await uow.evaluations.list_schema_versions(
                project_id, schema_a.id
            )
            empty_batch = await uow.evaluations.get_latest_schema_versions(
                project_id, []
            )
            batched = await uow.evaluations.get_latest_schema_versions(
                project_id, [schema_a.id, schema_b.id, foreign.id, uuid4()]
            )

        assert fetched_v1 is not None
        assert "mutated" not in fetched_v1.fields["properties"]
        fetched_v1.fields["properties"]["caller_edit"] = True
        assert cross_v1 is None
        assert [item.version for item in versions] == [2, 1]
        assert empty_batch == {}
        assert set(batched.keys()) == {schema_a.id, schema_b.id}
        assert batched[schema_a.id].version == 2
        assert "mutated" not in batched[schema_a.id].fields["properties"]
        assert batched[schema_b.id].fields == {"flag": True}

        async with uow_factory() as uow:
            refetched_v1 = await uow.evaluations.get_schema_version(
                project_id, schema_a.id, 1
            )
            assert refetched_v1 is not None
            assert "caller_edit" not in refetched_v1.fields["properties"]

            archived_first = await uow.evaluations.update_schema(
                project_id, schema_a.id, archived_at=t3, updated_at=t3
            )
            archived_second = await uow.evaluations.update_schema(
                project_id,
                schema_a.id,
                archived_at=t3 + timedelta(hours=1),
                updated_at=t3 + timedelta(hours=1),
            )

        assert archived_first is not None and archived_first.archived_at == t3
        assert archived_second is not None
        assert archived_second.archived_at == t3
        assert archived_second.updated_at == archived_first.updated_at

        with pytest.raises(ValueError):
            async with uow_factory() as uow:
                await uow.evaluations.create_schema_version(
                    project_id, schema_a.id, {"blocked": True}
                )

        async with uow_factory() as uow:
            assert (
                await uow.evaluations.restore_schema(other_project_id, schema_a.id)
                is None
            )
            restored = await uow.evaluations.restore_schema(
                project_id, schema_a.id, updated_at=t4
            )
            restored_again = await uow.evaluations.restore_schema(
                project_id, schema_a.id, updated_at=t4 + timedelta(hours=1)
            )
            v3 = await uow.evaluations.create_schema_version(
                project_id, schema_a.id, {"restored": True}, created_at=t4
            )

        assert restored is not None and restored.archived_at is None
        assert restored_again is not None
        assert restored_again.updated_at == restored.updated_at
        assert v3.version == 3

    # --- Runs & Payloads CRUD, Isolation, Filtering & Cursor Pagination ---

    @pytest.mark.asyncio
    async def test_runs_and_payloads_crud_isolation_filtering_and_cursor(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
        other_project_id: UUID,
    ) -> None:
        t1 = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 10, 11, 0, tzinfo=timezone.utc)
        t3 = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)

        scores = {"accuracy": 0.91}
        variables = {"user": "Ada"}
        raw_output = {"reply": "Hello Ada"}

        async with uow_factory() as uow:
            await uow.prompts.create_prompt(project_id, "alpha-prompt", created_at=t1)
            v_alpha = await uow.prompts.create_prompt_version(
                project_id, "alpha-prompt", "Hello {{user}}", created_at=t1
            )
            await uow.prompts.create_prompt(project_id, "beta-prompt", created_at=t1)
            v_beta = await uow.prompts.create_prompt_version(
                project_id, "beta-prompt", "Bye {{user}}", created_at=t1
            )
            await uow.prompts.create_prompt(
                other_project_id, "alpha-prompt", created_at=t1
            )
            v_foreign = await uow.prompts.create_prompt_version(
                other_project_id, "alpha-prompt", "Foreign", created_at=t1
            )

            schema = await uow.evaluations.create_schema(
                project_id, "eval-v1", {"score": "number"}, created_at=t1
            )

            r_old = await uow.evaluations.create_run(
                project_id=project_id,
                prompt_version_id=v_alpha.id,
                source="sdk",
                status="success",
                model="gpt-4.1",
                latency_ms=100,
                input_tokens=10,
                output_tokens=20,
                cost_micros=300,
                evaluation_schema_id=schema.id,
                evaluation_schema_version=1,
                eval_scores=scores,
                input_variables=variables,
                raw_output=raw_output,
                created_at=t1,
            )
            scores["accuracy"] = 0.0
            variables["user"] = "Mutated"
            raw_output["reply"] = "Mutated"

            r_tie_a = await uow.evaluations.create_run(
                project_id=project_id,
                prompt_version_id=v_beta.id,
                source="playground",
                status="error",
                model="gpt-4.1-mini",
                latency_ms=250,
                error_code="UPSTREAM_500",
                created_at=t2,
            )
            r_tie_b = await uow.evaluations.create_run(
                project_id=project_id,
                prompt_version_id=v_alpha.id,
                source="sdk",
                status="timeout",
                model="gpt-4.1",
                latency_ms=5000,
                error_code="TIMEOUT",
                created_at=t2,
            )
            await uow.evaluations.create_run(
                project_id=other_project_id,
                prompt_version_id=v_foreign.id,
                source="sdk",
                status="success",
                model="gpt-4.1",
                latency_ms=50,
                created_at=t3,
            )

        async with uow_factory() as uow:
            fetched_run = await uow.evaluations.get_run(project_id, r_old.id)
            fetched_payload = await uow.evaluations.get_run_payload(
                project_id, r_old.id
            )
            assert await uow.evaluations.get_run(other_project_id, r_old.id) is None
            assert (
                await uow.evaluations.get_run_payload(other_project_id, r_old.id)
                is None
            )
            assert await uow.evaluations.get_run(project_id, uuid4()) is None

            page1, cursor1 = await uow.evaluations.list_runs(project_id, limit=2)
            page2, cursor2 = await uow.evaluations.list_runs(
                project_id, cursor=cursor1, limit=2
            )

            by_prompt_name, _ = await uow.evaluations.list_runs(
                project_id, prompt_name="alpha-prompt"
            )
            by_version, _ = await uow.evaluations.list_runs(
                project_id, prompt_version_id=v_beta.id
            )
            by_filters, _ = await uow.evaluations.list_runs(
                project_id,
                status="success",
                source="sdk",
                model="gpt-4.1",
                evaluation_schema_id=schema.id,
            )

        assert fetched_run is not None
        assert fetched_run.eval_scores == {"accuracy": 0.91}
        assert fetched_payload is not None
        assert fetched_payload.input_variables == {"user": "Ada"}
        assert fetched_payload.raw_output == {"reply": "Hello Ada"}

        expected_t2_desc = sorted(
            [r_tie_a, r_tie_b],
            key=lambda item: (item.created_at, str(item.id)),
            reverse=True,
        )
        assert cursor1 is not None
        assert cursor2 is None
        assert [r.id for r in page1 + page2] == [
            expected_t2_desc[0].id,
            expected_t2_desc[1].id,
            r_old.id,
        ]
        assert {r.id for r in by_prompt_name} == {r_old.id, r_tie_b.id}
        assert [r.id for r in by_version] == [r_tie_a.id]
        assert [r.id for r in by_filters] == [r_old.id]

        with pytest.raises(ValueError):
            async with uow_factory() as uow:
                await uow.evaluations.list_runs(project_id, cursor="bad-cursor!")

    # --- UnitOfWork Transactional Rollback ---

    @pytest.mark.asyncio
    async def test_uow_rolls_back_schemas_versions_and_runs_on_exception(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
    ) -> None:
        t1 = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)

        async with uow_factory() as uow:
            await uow.prompts.create_prompt(project_id, "base-prompt", created_at=t1)
            v1 = await uow.prompts.create_prompt_version(
                project_id, "base-prompt", "Base template", created_at=t1
            )
            baseline_schema = await uow.evaluations.create_schema(
                project_id, "baseline-schema", {"v": 1}, created_at=t1
            )
            baseline_run = await uow.evaluations.create_run(
                project_id=project_id,
                prompt_version_id=v1.id,
                source="sdk",
                status="success",
                model="gpt-4.1",
                latency_ms=100,
                evaluation_schema_id=baseline_schema.id,
                evaluation_schema_version=1,
                created_at=t1,
            )

        with pytest.raises(RuntimeError, match="abort evaluation transaction"):
            async with uow_factory() as uow:
                await uow.evaluations.create_schema(
                    project_id, "ephemeral-schema", {"v": 1}
                )
                await uow.evaluations.update_schema(
                    project_id, baseline_schema.id, name="mutated-name"
                )
                await uow.evaluations.create_schema_version(
                    project_id, baseline_schema.id, {"v": 2}
                )
                await uow.evaluations.update_schema(
                    project_id,
                    baseline_schema.id,
                    archived_at=t1 + timedelta(hours=1),
                )
                await uow.evaluations.create_run(
                    project_id=project_id,
                    prompt_version_id=v1.id,
                    source="playground",
                    status="error",
                    model="gpt-4.1",
                    latency_ms=50,
                    error_code="ABORTED",
                )
                raise RuntimeError("abort evaluation transaction")

        async with uow_factory() as uow:
            schemas, _ = await uow.evaluations.list_schemas(
                project_id, include_archived=True
            )
            persisted_schema = await uow.evaluations.get_schema(
                project_id, baseline_schema.id
            )
            runs, _ = await uow.evaluations.list_runs(project_id)

        assert [s.id for s in schemas] == [baseline_schema.id]
        assert persisted_schema is not None
        assert persisted_schema.name == "baseline-schema"
        assert persisted_schema.latest_version == 1
        assert persisted_schema.archived_at is None
        assert [r.id for r in runs] == [baseline_run.id]


class TestMockEvaluationRepositoryContract(EvaluationRepositoryContractTests):
    """Run the shared Evaluation repository contract suite against MockEvaluationRepository."""

    @pytest.fixture()
    def uow_factory(self) -> UowFactory:
        prompt_repo = MockPromptRepository()
        eval_repo = MockEvaluationRepository(prompt_repository=prompt_repo)
        return lambda: MockUnitOfWork(prompts=prompt_repo, evaluations=eval_repo)

    @pytest.fixture()
    def project_id(self) -> UUID:
        return uuid4()

    @pytest.fixture()
    def other_project_id(self) -> UUID:
        return uuid4()
