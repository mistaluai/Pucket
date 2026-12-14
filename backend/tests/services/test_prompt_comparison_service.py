import pytest

from core.dependencies import (
    get_prompt_comparison_service,
    get_prompt_repository,
)
from repositories.mock.auth_mock_repository import SEED_OWNER_ID
from repositories.mock.project_mock_repository import SEED_PROJECT_ID
from repositories.mock.prompt_mock_repository import MockPromptRepository
from services.errors import NotFoundError
from services.mock.prompt_comparison_mock import PromptComparisonService


@pytest.fixture()
def repo() -> MockPromptRepository:
    return MockPromptRepository()


@pytest.fixture()
def comparison_service(repo: MockPromptRepository) -> PromptComparisonService:
    return PromptComparisonService(repo)


def test_dependency_injection_shares_same_repository_instance():
    repo = get_prompt_repository()
    service = get_prompt_comparison_service()

    assert isinstance(service, PromptComparisonService)
    assert service._repository is repo


@pytest.mark.asyncio
async def test_compare_by_version_numbers_template_and_config_diffs(
    repo: MockPromptRepository,
    comparison_service: PromptComparisonService,
):
    repo.create_prompt(SEED_PROJECT_ID, "diff-demo")
    repo.create_prompt_version(
        project_id=SEED_PROJECT_ID,
        prompt_name="diff-demo",
        template="Line 1\nOld line 2\nLine 3",
        config={"model": "gpt-4.1", "temperature": 0.5, "legacy": True},
        change_summary="Initial version",
        created_by=str(SEED_OWNER_ID),
    )
    repo.create_prompt_version(
        project_id=SEED_PROJECT_ID,
        prompt_name="diff-demo",
        template="Line 1\nNew line 2\nLine 3\nAdded line 4",
        config={"model": "gpt-4.1", "temperature": 0.2, "max_tokens": 2000},
        change_summary="Updated wording and config",
        created_by=str(SEED_OWNER_ID),
    )

    result = await comparison_service.compare_versions(
        project_id=SEED_PROJECT_ID,
        prompt_name="diff-demo",
        base_ref="1",
        target_ref="2",
    )

    assert result.project_id == SEED_PROJECT_ID
    assert result.prompt_name == "diff-demo"
    assert result.has_changes is True

    assert result.base.ref == "1"
    assert result.base.resolved_by == "version"
    assert result.base.version_number == 1
    assert result.base.change_summary == "Initial version"

    assert result.target.ref == "2"
    assert result.target.resolved_by == "version"
    assert result.target.version_number == 2
    assert result.target.change_summary == "Updated wording and config"

    # Template diff checks
    td = result.template_diff
    assert td.has_changes is True
    assert td.added_lines == 2
    assert td.removed_lines == 1
    assert td.unchanged_lines == 2
    assert "--- v1" in td.unified_diff
    assert "+++ v2" in td.unified_diff
    assert [
        (line.type, line.content, line.base_line, line.target_line) for line in td.lines
    ] == [
        ("unchanged", "Line 1", 1, 1),
        ("removed", "Old line 2", 2, None),
        ("added", "New line 2", None, 2),
        ("unchanged", "Line 3", 3, 3),
        ("added", "Added line 4", None, 4),
    ]

    # Config diff checks
    cd = result.config_diff
    assert cd.has_changes is True
    assert cd.added == {"max_tokens": 2000}
    assert cd.removed == {"legacy": True}
    assert set(cd.changed.keys()) == {"temperature"}
    assert cd.changed["temperature"].base == 0.5
    assert cd.changed["temperature"].target == 0.2


@pytest.mark.asyncio
async def test_compare_resolves_label_and_latest_and_trims_whitespace(
    repo: MockPromptRepository,
    comparison_service: PromptComparisonService,
):
    repo.upsert_label(SEED_PROJECT_ID, "code-reviewer", "production", 1)

    result = await comparison_service.compare_versions(
        project_id=SEED_PROJECT_ID,
        prompt_name="code-reviewer",
        base_ref="  production  ",
        target_ref=" latest ",
    )

    assert result.has_changes is True
    assert result.base.ref == "  production  "
    assert result.base.resolved_by == "label"
    assert result.base.version_number == 1

    assert result.target.ref == " latest "
    assert result.target.resolved_by == "latest"
    assert result.target.version_number == 2


@pytest.mark.asyncio
async def test_compare_identical_versions_succeeds_with_no_changes(
    comparison_service: PromptComparisonService,
):
    # welcome-email has v1 with label "production" -> 1
    result = await comparison_service.compare_versions(
        project_id=SEED_PROJECT_ID,
        prompt_name="welcome-email",
        base_ref="1",
        target_ref="production",
    )

    assert result.has_changes is False
    assert result.base.resolved_by == "version"
    assert result.target.resolved_by == "label"
    assert result.base.version_number == 1
    assert result.target.version_number == 1

    assert result.template_diff.has_changes is False
    assert result.template_diff.unified_diff == ""
    assert result.template_diff.added_lines == 0
    assert result.template_diff.removed_lines == 0
    assert result.template_diff.unchanged_lines == 1

    assert result.config_diff.has_changes is False
    assert result.config_diff.added == {}
    assert result.config_diff.removed == {}
    assert result.config_diff.changed == {}


@pytest.mark.asyncio
async def test_compare_allows_archived_prompt(
    comparison_service: PromptComparisonService,
):
    result = await comparison_service.compare_versions(
        project_id=SEED_PROJECT_ID,
        prompt_name="old-archived-prompt",
        base_ref="1",
        target_ref="latest",
    )

    assert result.has_changes is False
    assert result.base.version_number == 1
    assert result.target.version_number == 1
    assert result.target.resolved_by == "latest"


@pytest.mark.asyncio
async def test_compare_missing_prompt_version_label_or_empty_latest_raises_404(
    repo: MockPromptRepository,
    comparison_service: PromptComparisonService,
):
    # Missing prompt
    with pytest.raises(NotFoundError):
        await comparison_service.compare_versions(
            SEED_PROJECT_ID, "nonexistent", "1", "2"
        )

    # Version < 1 ("0")
    with pytest.raises(NotFoundError):
        await comparison_service.compare_versions(
            SEED_PROJECT_ID, "code-reviewer", "0", "1"
        )

    # Nonexistent version number
    with pytest.raises(NotFoundError):
        await comparison_service.compare_versions(
            SEED_PROJECT_ID, "code-reviewer", "1", "99"
        )

    # Unknown label / reference
    with pytest.raises(NotFoundError):
        await comparison_service.compare_versions(
            SEED_PROJECT_ID, "code-reviewer", "unknown-label", "latest"
        )

    # Prompt with no versions cannot resolve "latest"
    repo.create_prompt(SEED_PROJECT_ID, "empty-prompt")
    with pytest.raises(NotFoundError):
        await comparison_service.compare_versions(
            SEED_PROJECT_ID, "empty-prompt", "latest", "latest"
        )

    # Unicode superscript digits must return 404 (not crash with ValueError)
    with pytest.raises(NotFoundError):
        await comparison_service.compare_versions(
            SEED_PROJECT_ID, "code-reviewer", "²", "1"
        )
