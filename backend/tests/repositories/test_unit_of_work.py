import pytest

from app.interfaces.repositories.errors import DuplicateEntityError, RepositoryError
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.models.project import ProjectRole
from app.repositories.mock.auth_mock_repository import (
    MockAuthRepository,
    SEED_OWNER_ID,
)
from app.repositories.mock.evaluation_mock_repository import MockEvaluationRepository
from app.repositories.mock.project_mock_repository import (
    MockProjectRepository,
    SEED_PROJECT_ID,
)
from app.repositories.mock.prompt_mock_repository import MockPromptRepository
from app.repositories.mock.unit_of_work import MockUnitOfWork


def test_duplicate_entity_error_preserves_structured_fields_and_default_message():
    err = DuplicateEntityError(
        entity="prompt",
        field="name",
        value="welcome-email",
        constraint="uq_prompts_project_id_name",
    )

    assert isinstance(err, RepositoryError)
    assert str(err) == "Duplicate prompt.name: welcome-email"
    assert err.entity == "prompt"
    assert err.field == "name"
    assert err.value == "welcome-email"
    assert err.constraint == "uq_prompts_project_id_name"

    custom = DuplicateEntityError("Custom conflict", entity="user", field="email")
    assert str(custom) == "Custom conflict"
    assert custom.entity == "user"
    assert custom.field == "email"
    assert custom.value is None
    assert custom.constraint is None


@pytest.mark.asyncio
async def test_mock_repositories_attach_structured_metadata_to_duplicate_errors():
    auth_repo = MockAuthRepository()
    with pytest.raises(DuplicateEntityError) as auth_exc:
        await auth_repo.create_user("owner@pucket.dev", "hash")
    assert auth_exc.value.entity == "user"
    assert auth_exc.value.field == "email"
    assert auth_exc.value.value == "owner@pucket.dev"
    assert auth_exc.value.constraint == "uq_users_email"

    project_repo = MockProjectRepository()
    with pytest.raises(DuplicateEntityError) as member_exc:
        await project_repo.add_member(SEED_PROJECT_ID, SEED_OWNER_ID, ProjectRole.OWNER)
    assert member_exc.value.entity == "project_member"
    assert member_exc.value.field == "user_id"

    prompt_repo = MockPromptRepository()
    with pytest.raises(DuplicateEntityError) as prompt_exc:
        await prompt_repo.create_prompt(SEED_PROJECT_ID, "welcome-email")
    assert prompt_exc.value.entity == "prompt"
    assert prompt_exc.value.field == "name"
    assert prompt_exc.value.value == "welcome-email"

    eval_repo = MockEvaluationRepository()
    with pytest.raises(DuplicateEntityError) as schema_exc:
        await eval_repo.create_schema(SEED_PROJECT_ID, "quality-review", {})
    assert schema_exc.value.entity == "evaluation_schema"
    assert schema_exc.value.field == "name"
    assert schema_exc.value.value == "quality-review"
    assert schema_exc.value.constraint == "uq_evaluation_schemas_project_id_name"


@pytest.mark.asyncio
async def test_mock_uow_commits_changes_on_clean_exit():
    prompt_repo = MockPromptRepository()
    uow: UnitOfWorkProtocol = MockUnitOfWork(prompts=prompt_repo)
    assert isinstance(uow, MockUnitOfWork)

    async with uow:
        await uow.prompts.create_prompt(SEED_PROJECT_ID, "committed-prompt")
        await uow.prompts.create_prompt_version(
            project_id=SEED_PROJECT_ID,
            prompt_name="committed-prompt",
            template="Hello {{name}}",
            created_by=SEED_OWNER_ID,
            created_by_type="user",
        )
        await uow.prompts.upsert_label(
            SEED_PROJECT_ID, "committed-prompt", "staging", 1
        )

    prompt = await prompt_repo.get_prompt(SEED_PROJECT_ID, "committed-prompt")
    assert prompt is not None
    assert prompt.latest_version == 1
    assert await prompt_repo.get_labels_for_prompt(
        SEED_PROJECT_ID, "committed-prompt"
    ) == {"staging": 1}


@pytest.mark.asyncio
async def test_mock_uow_rolls_back_partial_writes_across_multiple_repositories():
    auth_repo = MockAuthRepository()
    project_repo = MockProjectRepository()
    prompt_repo = MockPromptRepository()
    eval_repo = MockEvaluationRepository(prompt_repository=prompt_repo)
    uow = MockUnitOfWork(
        auth=auth_repo,
        projects=project_repo,
        prompts=prompt_repo,
        evaluations=eval_repo,
    )

    with pytest.raises(RuntimeError, match="boom"):
        async with uow:
            user = await uow.auth.create_user("rollback@example.com", "hashed-pw")
            project = await uow.projects.create_project(
                "Temp Project", owner_id=user.id
            )
            await uow.prompts.create_prompt(project.id, "partial-prompt")
            v1 = await uow.prompts.create_prompt_version(
                project_id=project.id,
                prompt_name="partial-prompt",
                template="Nested write",
                config={"nested": {"flag": True}},
                created_by=user.id,
                created_by_type="user",
            )
            await uow.prompts.upsert_label(
                project.id, "partial-prompt", "production", 1
            )
            await uow.evaluations.create_schema(
                project.id, "temp-schema", {"properties": {"score": {"type": "number"}}}
            )
            await uow.evaluations.create_run(
                project_id=project.id,
                prompt_version_id=v1.id,
                source="sdk",
                status="success",
                model="gpt-4.1",
                latency_ms=42,
            )
            raise RuntimeError("boom")

    assert await auth_repo.get_by_email("rollback@example.com") is None
    projects, _ = await project_repo.list_projects_for_user(SEED_OWNER_ID)
    assert len(projects) == 1
    assert await prompt_repo.get_prompt(SEED_PROJECT_ID, "welcome-email") is not None
    schemas, _ = await eval_repo.list_schemas(SEED_PROJECT_ID)
    assert schemas[0].name == "quality-review"


@pytest.mark.asyncio
async def test_mock_uow_rolls_back_mutations_to_existing_records_and_nested_dicts():
    prompt_repo = MockPromptRepository()
    eval_repo = MockEvaluationRepository(prompt_repository=prompt_repo)
    uow = MockUnitOfWork(prompts=prompt_repo, evaluations=eval_repo)

    before_labels = await prompt_repo.get_labels_for_prompt(
        SEED_PROJECT_ID, "welcome-email"
    )
    before_schemas, _ = await eval_repo.list_schemas(SEED_PROJECT_ID)
    before_schema_id = before_schemas[0].id
    before_name = before_schemas[0].name

    with pytest.raises(ValueError, match="abort"):
        async with uow:
            await uow.prompts.upsert_label(
                SEED_PROJECT_ID, "welcome-email", "canary", 1
            )
            await uow.prompts.archive_prompt(SEED_PROJECT_ID, "draft-classifier")
            await uow.evaluations.update_schema(
                SEED_PROJECT_ID, before_schema_id, name="renamed-before-fail"
            )
            await uow.evaluations.create_schema_version(
                SEED_PROJECT_ID,
                before_schema_id,
                {"properties": {"mutated": {"type": "boolean"}}},
            )
            raise ValueError("abort")

    assert (
        await prompt_repo.get_labels_for_prompt(SEED_PROJECT_ID, "welcome-email")
        == before_labels
    )
    draft = await prompt_repo.get_prompt(SEED_PROJECT_ID, "draft-classifier")
    assert draft is not None and draft.archived is False
    schema_after = await eval_repo.get_schema(SEED_PROJECT_ID, before_schema_id)
    assert schema_after is not None
    assert schema_after.name == before_name
    assert schema_after.latest_version == 1


@pytest.mark.asyncio
async def test_mock_uow_is_non_reentrant_and_supports_sequential_reuse():
    prompt_repo = MockPromptRepository()
    uow = MockUnitOfWork(prompts=prompt_repo)

    async with uow:
        await uow.prompts.create_prompt(SEED_PROJECT_ID, "first-tx")
        with pytest.raises(RuntimeError, match="not reentrant"):
            async with uow:
                pass

    # Outer transaction still committed cleanly after caught inner reentrancy error
    assert await prompt_repo.get_prompt(SEED_PROJECT_ID, "first-tx") is not None

    # Sequential reuse works cleanly
    async with uow:
        await uow.prompts.create_prompt(SEED_PROJECT_ID, "second-tx")

    assert await prompt_repo.get_prompt(SEED_PROJECT_ID, "second-tx") is not None


@pytest.mark.asyncio
async def test_mock_uow_guards_out_of_context_calls_and_unattached_repos():
    prompt_repo = MockPromptRepository()
    uow = MockUnitOfWork(prompts=prompt_repo)

    with pytest.raises(RuntimeError, match="not attached"):
        _ = uow.auth
    with pytest.raises(RuntimeError, match="not attached"):
        _ = uow.projects
    with pytest.raises(RuntimeError, match="not attached"):
        _ = uow.evaluations
    with pytest.raises(RuntimeError, match="not attached"):
        _ = uow.experiments

    with pytest.raises(RuntimeError, match="outside an active UnitOfWork"):
        await uow.commit()
    with pytest.raises(RuntimeError, match="outside an active UnitOfWork"):
        await uow.rollback()
