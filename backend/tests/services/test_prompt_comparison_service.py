import pytest

from app.core.dependencies import (
    get_prompt_comparison_service,
    get_prompt_repository,
)
from app.repositories.mock.auth_mock_repository import SEED_OWNER_ID
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID
from app.repositories.mock.prompt_mock_repository import MockPromptRepository
from app.services.errors import NotFoundError
from app.services.errors import BadRequestError, ConflictError
from app.services.prompt_comparison_service import PromptComparisonService
from app.interfaces.repositories.errors import RepositoryError
from typing import Any, cast
from unittest.mock import MagicMock
from uuid import UUID, uuid4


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
        created_by=SEED_OWNER_ID,
        created_by_type="user",
    )
    repo.create_prompt_version(
        project_id=SEED_PROJECT_ID,
        prompt_name="diff-demo",
        template="Line 1\nNew line 2\nLine 3\nAdded line 4",
        config={"model": "gpt-4.1", "temperature": 0.2, "max_tokens": 2000},
        change_summary="Updated wording and config",
        created_by=SEED_OWNER_ID,
        created_by_type="user",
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
    assert result.base.created_by == SEED_OWNER_ID
    assert result.base.created_by_type == "user"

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


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("project_id", "prompt_name", "base_ref", "target_ref"),
    [
        (cast(Any, ""), "code-reviewer", "1", "2"),
        (cast(Any, "not-a-uuid"), "code-reviewer", "1", "2"),
        (SEED_PROJECT_ID, "Bad_Name", "1", "2"),
        (SEED_PROJECT_ID, "code-reviewer", "", "2"),
        (SEED_PROJECT_ID, "code-reviewer", "1", "   "),
        (SEED_PROJECT_ID, "code-reviewer", "not a label", "2"),
    ],
)
async def test_compare_rejects_invalid_direct_service_inputs(
    comparison_service: PromptComparisonService,
    project_id: UUID,
    prompt_name: str,
    base_ref: str,
    target_ref: str,
):
    with pytest.raises(BadRequestError):
        await comparison_service.compare_versions(
            project_id, prompt_name, base_ref, target_ref
        )


@pytest.mark.asyncio
async def test_compare_maps_repository_failures_to_domain_errors():
    repo = MagicMock(wraps=MockPromptRepository())
    repo.get_prompt.side_effect = RepositoryError("storage unavailable")
    service = PromptComparisonService(repo)

    with pytest.raises(ConflictError):
        await service.compare_versions(SEED_PROJECT_ID, "code-reviewer", "1", "2")


@pytest.mark.asyncio
async def test_compare_rejects_version_from_wrong_prompt_scope():
    repo = MockPromptRepository()
    original = repo.get_prompt_version

    def wrong_scope_version(*args, **kwargs):
        version = original(*args, **kwargs)
        if version is None:
            return None
        return version.__class__(
            id=version.id,
            prompt_id=uuid4(),
            project_id=version.project_id,
            prompt_name=version.prompt_name,
            version_number=version.version_number,
            template=version.template,
            config=version.config,
            change_summary=version.change_summary,
            created_by=version.created_by,
            created_by_type=version.created_by_type,
            created_at=version.created_at,
        )

    repo.get_prompt_version = wrong_scope_version
    service = PromptComparisonService(repo)

    with pytest.raises(BadRequestError):
        await service.compare_versions(SEED_PROJECT_ID, "code-reviewer", "1", "2")


@pytest.mark.asyncio
async def test_identical_comparison_is_repeatable_and_does_not_mutate_repository():
    repo = MockPromptRepository()
    service = PromptComparisonService(repo)

    first = await service.compare_versions(
        SEED_PROJECT_ID, "welcome-email", "production", "1"
    )
    second = await service.compare_versions(
        SEED_PROJECT_ID, "welcome-email", "production", "1"
    )

    assert first.model_dump() == second.model_dump()
    assert repo.get_latest_version_number(SEED_PROJECT_ID, "welcome-email") == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_ref", ["00", "01", "002", "1" * 101, "1" * 5000])
async def test_compare_rejects_leading_zero_and_oversized_numeric_refs(
    comparison_service: PromptComparisonService, bad_ref: str
):
    with pytest.raises(BadRequestError):
        await comparison_service.compare_versions(
            SEED_PROJECT_ID, "code-reviewer", bad_ref, "2"
        )


@pytest.mark.asyncio
async def test_compare_config_diff_distinguishes_bool_from_int(
    repo: MockPromptRepository,
    comparison_service: PromptComparisonService,
):
    repo.create_prompt(SEED_PROJECT_ID, "bool-int-diff")
    repo.create_prompt_version(
        project_id=SEED_PROJECT_ID,
        prompt_name="bool-int-diff",
        template="Same template",
        config={
            "stream": 1,
            "cache": False,
            "nested": {"enabled": 0, "flags": [True]},
        },
        created_by=SEED_OWNER_ID,
        created_by_type="user",
    )
    repo.create_prompt_version(
        project_id=SEED_PROJECT_ID,
        prompt_name="bool-int-diff",
        template="Same template",
        config={
            "stream": True,
            "cache": 0,
            "nested": {"enabled": False, "flags": [1]},
        },
        created_by=SEED_OWNER_ID,
        created_by_type="user",
    )

    result = await comparison_service.compare_versions(
        SEED_PROJECT_ID, "bool-int-diff", "1", "2"
    )

    assert result.has_changes is True
    assert result.config_diff.has_changes is True
    assert set(result.config_diff.changed.keys()) == {"stream", "cache", "nested"}
    assert result.config_diff.changed["stream"].base == 1
    assert result.config_diff.changed["stream"].target is True
    assert result.config_diff.changed["cache"].base is False
    assert result.config_diff.changed["cache"].target == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("base_template", "target_template"),
    [
        ("Hello world", "Hello world\n"),
        ("Line 1\nLine 2", "Line 1\r\nLine 2"),
    ],
)
async def test_compare_detects_trailing_newline_and_crlf_as_whitespace_only_changes(
    repo: MockPromptRepository,
    comparison_service: PromptComparisonService,
    base_template: str,
    target_template: str,
):
    repo.create_prompt(SEED_PROJECT_ID, "ws-diff")
    repo.create_prompt_version(
        project_id=SEED_PROJECT_ID,
        prompt_name="ws-diff",
        template=base_template,
        config={},
        created_by=SEED_OWNER_ID,
        created_by_type="user",
    )
    repo.create_prompt_version(
        project_id=SEED_PROJECT_ID,
        prompt_name="ws-diff",
        template=target_template,
        config={},
        created_by=SEED_OWNER_ID,
        created_by_type="user",
    )

    result = await comparison_service.compare_versions(
        SEED_PROJECT_ID, "ws-diff", "1", "2"
    )

    assert result.has_changes is True
    assert result.template_diff.has_changes is True
    assert result.template_diff.whitespace_only_changes is True
    assert result.template_diff.added_lines == 0
    assert result.template_diff.removed_lines == 0
    assert result.template_diff.unified_diff == ""


@pytest.mark.asyncio
async def test_compare_does_not_split_on_unicode_line_separator(
    repo: MockPromptRepository,
    comparison_service: PromptComparisonService,
):
    repo.create_prompt(SEED_PROJECT_ID, "unicode-sep")
    repo.create_prompt_version(
        project_id=SEED_PROJECT_ID,
        prompt_name="unicode-sep",
        template="Line 1\u2028Line 2",
        config={},
        created_by=SEED_OWNER_ID,
        created_by_type="user",
    )
    repo.create_prompt_version(
        project_id=SEED_PROJECT_ID,
        prompt_name="unicode-sep",
        template="Line 1\nLine 2",
        config={},
        created_by=SEED_OWNER_ID,
        created_by_type="user",
    )

    result = await comparison_service.compare_versions(
        SEED_PROJECT_ID, "unicode-sep", "1", "2"
    )

    assert result.has_changes is True
    assert result.template_diff.has_changes is True
    assert result.template_diff.whitespace_only_changes is False
    assert result.template_diff.removed_lines == 1
    assert result.template_diff.added_lines == 2
