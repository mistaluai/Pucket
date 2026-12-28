from datetime import datetime, timezone
from uuid import UUID

import pytest

from app.core.dependencies import (
    get_prompt_repository,
    get_prompt_service,
    get_prompt_version_service,
    get_unit_of_work,
)
from app.repositories.mock.auth_mock_repository import SEED_OWNER_ID
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID
from app.repositories.mock.prompt_mock_repository import MockPromptRepository
from app.repositories.mock.unit_of_work import MockUnitOfWork
from app.schemas.prompt_version import CreatePromptVersionRequest
from app.services.errors import ConflictError, NotFoundError
from app.services.prompt_service import PromptService
from app.services.prompt_version_service import PromptVersionService
from app.repositories.mock.experiment_mock_repository import MockExperimentRepository

PROJ_ALPHA_ID = UUID("77777777-7777-7777-7777-777777777710")
PROJ_MISSING_ID = UUID("77777777-7777-7777-7777-777777777711")
PROJ_A_ID = UUID("77777777-7777-7777-7777-777777777712")
PROJ_B_ID = UUID("77777777-7777-7777-7777-777777777713")


@pytest.fixture()
def repo() -> MockPromptRepository:
    return MockPromptRepository()


@pytest.fixture()
def services(repo: MockPromptRepository) -> tuple[PromptService, PromptVersionService]:
    return (
        PromptService(
            MockUnitOfWork(prompts=repo, experiments=MockExperimentRepository(repo))
        ),
        PromptVersionService(MockUnitOfWork(prompts=repo)),
    )


# --- Dependency Injection ---


def test_dependency_injection_shares_same_repository_instance():
    repo_a = get_prompt_repository()
    repo_b = get_prompt_repository()
    uow_a = get_unit_of_work()
    uow_b = get_unit_of_work()
    prompt_svc = get_prompt_service(uow=uow_a)
    version_svc = get_prompt_version_service(uow=uow_b)

    assert isinstance(prompt_svc, PromptService)
    assert isinstance(version_svc, PromptVersionService)

    assert repo_a is repo_b
    assert uow_a is not uow_b
    assert prompt_svc._uow is uow_a
    assert version_svc._uow is uow_b
    assert prompt_svc._uow.prompts is repo_a
    assert version_svc._uow.prompts is repo_a
    assert prompt_svc._uow.prompts is version_svc._uow.prompts


# --- Seed Data Consistency ---


@pytest.mark.asyncio
async def test_seeded_data_is_consistent_across_services(services):
    prompt_svc, version_svc = services

    listed = await prompt_svc.list_prompts(SEED_PROJECT_ID, include_archived=True)
    by_name = {item.name: item for item in listed.items}

    assert {
        "welcome-email",
        "draft-classifier",
        "code-reviewer",
        "old-archived-prompt",
    }.issubset(by_name.keys())
    assert by_name["welcome-email"].latest_version == 1
    assert by_name["welcome-email"].labels == {"production": 1}
    assert by_name["draft-classifier"].latest_version == 1
    assert by_name["code-reviewer"].latest_version == 2
    assert by_name["old-archived-prompt"].archived is True
    assert by_name["old-archived-prompt"].latest_version == 1

    v1 = await version_svc.get_version(SEED_PROJECT_ID, "code-reviewer", 1)
    v2 = await version_svc.get_version(SEED_PROJECT_ID, "code-reviewer", 2)
    assert v1.version_number == 1
    assert v2.version_number == 2


# --- Shared Storage & Cross-Service Visibility ---


@pytest.mark.asyncio
async def test_prompt_created_via_prompt_service_is_visible_to_version_service(
    services,
):
    prompt_svc, version_svc = services

    created = await prompt_svc.create_prompt_with_v1(
        project_id=PROJ_ALPHA_ID,
        name="summarizer",
        template="Summarize: {{text}}",
        config={"model": "gpt-4.1", "temperature": 0.2},
        labels=["staging"],
        created_by=SEED_OWNER_ID,
    )

    assert created.versions[0].version == 1

    v1 = await version_svc.get_version(PROJ_ALPHA_ID, "summarizer", 1)
    assert v1.prompt_name == "summarizer"
    assert v1.version_number == 1
    assert v1.template == "Summarize: {{text}}"
    assert v1.config == {"model": "gpt-4.1", "temperature": 0.2}

    history = await version_svc.list_versions(PROJ_ALPHA_ID, "summarizer")
    assert history.pagination.total_items == 1
    assert [item.version_number for item in history.items] == [1]


@pytest.mark.asyncio
async def test_version_created_via_version_service_updates_prompt_latest_version(
    services,
):
    prompt_svc, version_svc = services

    await prompt_svc.create_prompt_with_v1(
        project_id=PROJ_ALPHA_ID,
        name="translator",
        template="Translate to French: {{text}}",
        config={"temperature": 0.1},
        created_by=SEED_OWNER_ID,
    )

    v2 = await version_svc.create_version(
        project_id=PROJ_ALPHA_ID,
        prompt_name="translator",
        request=CreatePromptVersionRequest(
            template="Translate to Spanish: {{text}}",
            config={"temperature": 0.2},
            change_summary="Switch target language",
        ),
        created_by=SEED_OWNER_ID,
    )
    assert v2.version_number == 2

    listed = await prompt_svc.list_prompts(PROJ_ALPHA_ID)
    assert listed.pagination.total_items == 1
    assert listed.items[0].name == "translator"
    assert listed.items[0].latest_version == 2


# --- Prompt Version Behavior ---


@pytest.mark.asyncio
async def test_version_auto_increment_and_earlier_versions_immutable(services):
    prompt_svc, version_svc = services

    initial_config = {"model": "gpt-4.1", "temperature": 0.5}
    await prompt_svc.create_prompt_with_v1(
        project_id=PROJ_ALPHA_ID,
        name="qa-bot",
        template="Answer v1: {{q}}",
        config=initial_config,
        created_by=SEED_OWNER_ID,
    )
    # Mutating caller dict must not mutate stored v1
    initial_config["temperature"] = 0.99

    v2 = await version_svc.create_version(
        PROJ_ALPHA_ID,
        "qa-bot",
        CreatePromptVersionRequest(
            template="Answer v2: {{q}}",
            config={"model": "gpt-4.1", "temperature": 0.3},
            change_summary="Lowered temperature",
        ),
        created_by=SEED_OWNER_ID,
    )
    v3 = await version_svc.create_version(
        PROJ_ALPHA_ID,
        "qa-bot",
        CreatePromptVersionRequest(
            template="Answer v3: {{q}}",
            config={"model": "gpt-4.1", "temperature": 0.1},
            change_summary="Final tuning",
        ),
        created_by=SEED_OWNER_ID,
    )

    assert v2.version_number == 2
    assert v3.version_number == 3

    fetched_v1 = await version_svc.get_version(PROJ_ALPHA_ID, "qa-bot", 1)
    assert fetched_v1.template == "Answer v1: {{q}}"
    assert fetched_v1.config == {"model": "gpt-4.1", "temperature": 0.5}

    # Mutating returned response config must not affect subsequent reads
    fetched_v1.config["temperature"] = 1.5
    refetched_v1 = await version_svc.get_version(PROJ_ALPHA_ID, "qa-bot", 1)
    assert refetched_v1.config["temperature"] == 0.5


@pytest.mark.asyncio
async def test_list_versions_descending_and_paginated(services):
    prompt_svc, version_svc = services

    await prompt_svc.create_prompt_with_v1(
        PROJ_ALPHA_ID, "multi-v", "Template v1", created_by=SEED_OWNER_ID
    )
    for idx in range(2, 6):
        await version_svc.create_version(
            PROJ_ALPHA_ID,
            "multi-v",
            CreatePromptVersionRequest(
                template=f"Template v{idx}", change_summary=f"v{idx}"
            ),
            created_by=SEED_OWNER_ID,
        )

    page1 = await version_svc.list_versions(
        PROJ_ALPHA_ID, "multi-v", page=1, page_size=2
    )
    page2 = await version_svc.list_versions(
        PROJ_ALPHA_ID, "multi-v", page=2, page_size=2
    )
    page3 = await version_svc.list_versions(
        PROJ_ALPHA_ID, "multi-v", page=3, page_size=2
    )

    assert [i.version_number for i in page1.items] == [5, 4]
    assert page1.pagination.total_items == 5
    assert page1.pagination.total_pages == 3

    assert [i.version_number for i in page2.items] == [3, 2]
    assert [i.version_number for i in page3.items] == [1]


@pytest.mark.asyncio
async def test_missing_prompt_or_version_raises_not_found(services):
    _, version_svc = services

    with pytest.raises(NotFoundError):
        await version_svc.create_version(
            PROJ_MISSING_ID,
            "does-not-exist",
            CreatePromptVersionRequest(template="Hello"),
            created_by=SEED_OWNER_ID,
        )

    with pytest.raises(NotFoundError):
        await version_svc.get_version(PROJ_MISSING_ID, "does-not-exist", 1)

    with pytest.raises(NotFoundError):
        await version_svc.list_versions(PROJ_MISSING_ID, "does-not-exist")

    with pytest.raises(NotFoundError):
        await version_svc.get_version(SEED_PROJECT_ID, "code-reviewer", 99)


# --- Prompt Behavior ---


@pytest.mark.asyncio
async def test_duplicate_prompt_name_scoped_per_project(services):
    prompt_svc, _ = services

    await prompt_svc.create_prompt_with_v1(
        PROJ_A_ID,
        "shared-name",
        "Template A",
        created_by=SEED_OWNER_ID,
    )
    # Same name in different project is allowed
    other = await prompt_svc.create_prompt_with_v1(
        PROJ_B_ID,
        "shared-name",
        "Template B",
        created_by=SEED_OWNER_ID,
    )
    assert other.project_id == PROJ_B_ID

    # Duplicate in same project raises ConflictError
    with pytest.raises(ConflictError):
        await prompt_svc.create_prompt_with_v1(
            PROJ_A_ID,
            "shared-name",
            "Duplicate",
            created_by=SEED_OWNER_ID,
        )


@pytest.mark.asyncio
async def test_archive_prompt_preserves_version_history_and_respects_active_labels(
    services,
):
    prompt_svc, version_svc = services

    await prompt_svc.create_prompt_with_v1(
        PROJ_A_ID, "ephemeral", "v1 template", created_by=SEED_OWNER_ID
    )
    await version_svc.create_version(
        PROJ_A_ID,
        "ephemeral",
        CreatePromptVersionRequest(template="v2 template", change_summary="v2"),
        created_by=SEED_OWNER_ID,
    )

    archived = await prompt_svc.archive_prompt(PROJ_A_ID, "ephemeral")
    assert archived.status == "archived"

    # Excluded by default, included when include_archived=True
    active_list = await prompt_svc.list_prompts(PROJ_A_ID, include_archived=False)
    assert active_list.pagination.total_items == 0
    assert active_list.pagination.total_pages == 0

    all_list = await prompt_svc.list_prompts(PROJ_A_ID, include_archived=True)
    assert all_list.pagination.total_items == 1
    assert all_list.items[0].archived is True
    assert all_list.items[0].latest_version == 2

    # Version history remains intact
    history = await version_svc.list_versions(PROJ_A_ID, "ephemeral")
    assert [v.version_number for v in history.items] == [2, 1]

    # Prompt with active label cannot be archived
    with pytest.raises(ConflictError):
        await prompt_svc.archive_prompt(SEED_PROJECT_ID, "welcome-email")


@pytest.mark.asyncio
async def test_archive_prompt_is_idempotent_and_preserves_timestamps(
    repo: MockPromptRepository,
):
    first_ts = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    second_ts = datetime(2026, 12, 10, 13, 0, tzinfo=timezone.utc)

    first = await repo.archive_prompt(
        SEED_PROJECT_ID, "draft-classifier", archived_at=first_ts
    )
    assert first is not None
    assert first.archived_at == first_ts
    assert first.updated_at == first_ts

    second = await repo.archive_prompt(
        SEED_PROJECT_ID, "draft-classifier", archived_at=second_ts
    )
    assert second is not None
    assert second.archived_at == first_ts
    assert second.updated_at == first_ts
