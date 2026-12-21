from dataclasses import replace
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.core.dependencies import (
    get_auth_repository,
    get_project_repository,
    get_project_service,
)
from app.interfaces.repositories.errors import DuplicateEntityError
from app.repositories.mock.auth_mock_repository import (
    MockAuthRepository,
    SEED_COLLAB_ID,
    SEED_OWNER_ID,
)
from app.repositories.mock.project_mock_repository import (
    DuplicateMemberError,
    MockProjectRepository,
    SEED_PROJECT_ID,
)
from app.schemas.projects import (
    AddProjectMemberRequest,
    CreateProjectRequest,
    DeleteProjectResponse,
    ProjectRole,
    RemoveProjectMemberResponse,
    UpdateProjectRequest,
)
from app.services.errors import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
)
from app.services.project_service import ProjectService


@pytest.fixture()
def project_repo() -> MockProjectRepository:
    return MockProjectRepository()


@pytest.fixture()
def auth_repo() -> MockAuthRepository:
    return MockAuthRepository()


@pytest.fixture()
def service(
    project_repo: MockProjectRepository,
    auth_repo: MockAuthRepository,
) -> ProjectService:
    return ProjectService(project_repo, auth_repo)


def test_dependency_injection_uses_production_project_service():
    service = get_project_service()

    assert isinstance(service, ProjectService)
    assert service._project_repo is get_project_repository()
    assert service._users is get_auth_repository()


@pytest.mark.asyncio
async def test_create_list_get_and_delete_project(service: ProjectService):
    created = await service.create_project(
        owner_id=SEED_OWNER_ID,
        request=CreateProjectRequest(name="Support Bot", description="Initial"),
    )

    assert created.name == "Support Bot"
    assert created.description == "Initial"
    assert created.owner_id == SEED_OWNER_ID
    assert created.role == ProjectRole.OWNER

    listed = await service.list_user_projects(SEED_OWNER_ID)
    assert created.id in [item.id for item in listed.items]

    fetched = await service.get_project(created.id, SEED_OWNER_ID)
    assert fetched.id == created.id
    assert fetched.role == ProjectRole.OWNER

    deleted = await service.delete_project(created.id)
    assert deleted == DeleteProjectResponse(status="deleted", project_id=created.id)
    with pytest.raises(NotFoundError):
        await service.get_project(created.id, SEED_OWNER_ID)


@pytest.mark.asyncio
async def test_get_project_rejects_non_member_and_missing_project(
    service: ProjectService,
):
    with pytest.raises(NotFoundError):
        await service.get_project(uuid4(), SEED_OWNER_ID)

    with pytest.raises(ForbiddenError):
        await service.get_project(SEED_PROJECT_ID, uuid4())


@pytest.mark.asyncio
async def test_members_lifecycle_uses_user_repository_protocol_methods(
    monkeypatch: pytest.MonkeyPatch,
    project_repo: MockProjectRepository,
    auth_repo: MockAuthRepository,
):
    new_user = await auth_repo.create_user(
        email="member@example.com",
        password_hash="hashed-password",
        full_name="New Member",
    )
    get_by_email_spy = AsyncMock(wraps=auth_repo.get_by_email)
    get_by_id_spy = AsyncMock(wraps=auth_repo.get_by_id)
    monkeypatch.setattr(auth_repo, "get_by_email", get_by_email_spy)
    monkeypatch.setattr(auth_repo, "get_by_id", get_by_id_spy)
    svc = ProjectService(project_repo, auth_repo)

    added = await svc.add_member(
        SEED_PROJECT_ID,
        AddProjectMemberRequest(email="member@example.com"),
    )
    assert added.user_id == new_user.id
    assert added.role == ProjectRole.COLLABORATOR
    get_by_email_spy.assert_awaited_once_with("member@example.com")

    members = await svc.list_members(SEED_PROJECT_ID)
    assert new_user.id in [member.user_id for member in members.items]
    assert get_by_id_spy.await_count == 3

    with pytest.raises(ConflictError):
        await svc.add_member(
            SEED_PROJECT_ID,
            AddProjectMemberRequest(email="member@example.com"),
        )

    with pytest.raises(ForbiddenError):
        await svc.remove_member(SEED_PROJECT_ID, SEED_OWNER_ID)

    removed = await svc.remove_member(SEED_PROJECT_ID, new_user.id)
    assert removed == RemoveProjectMemberResponse(status="removed", user_id=new_user.id)

    with pytest.raises(NotFoundError):
        await svc.remove_member(SEED_PROJECT_ID, new_user.id)

    assert project_repo.get_member(SEED_PROJECT_ID, SEED_COLLAB_ID) is not None


@pytest.mark.asyncio
async def test_update_project_allows_owner(service: ProjectService):
    updated = await service.update_project(
        project_id=SEED_PROJECT_ID,
        user_id=SEED_OWNER_ID,
        request=UpdateProjectRequest(name="Pucket Renamed", description="New desc"),
    )

    assert updated.id == SEED_PROJECT_ID
    assert updated.name == "Pucket Renamed"
    assert updated.description == "New desc"
    assert updated.role == ProjectRole.OWNER


@pytest.mark.asyncio
@pytest.mark.parametrize("actor_id", [uuid4(), SEED_COLLAB_ID])
async def test_update_project_rejects_non_owner_without_mutating(
    project_repo: MockProjectRepository,
    service: ProjectService,
    actor_id,
):
    before = project_repo.get_project(SEED_PROJECT_ID)
    assert before is not None

    with pytest.raises(ForbiddenError):
        await service.update_project(
            project_id=SEED_PROJECT_ID,
            user_id=actor_id,
            request=UpdateProjectRequest(name="Hijacked", description="Bad"),
        )

    after = project_repo.get_project(SEED_PROJECT_ID)
    assert after is not None
    assert after.name == before.name
    assert after.description == before.description
    assert after.updated_at == before.updated_at


@pytest.mark.asyncio
async def test_update_project_missing_project_raises_not_found(
    service: ProjectService,
):
    with pytest.raises(NotFoundError):
        await service.update_project(
            project_id=uuid4(),
            user_id=SEED_OWNER_ID,
            request=UpdateProjectRequest(name="Nope"),
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("blank", ["", "   ", "not-a-uuid"])
async def test_blank_project_id_is_rejected_before_repo_calls(
    project_repo: MockProjectRepository,
    auth_repo: MockAuthRepository,
    blank: str,
):
    repo_spy = MagicMock(wraps=project_repo)
    svc = ProjectService(repo_spy, auth_repo)
    bad_project_id = cast(Any, blank)

    with pytest.raises(BadRequestError):
        await svc.get_project(bad_project_id, SEED_OWNER_ID)

    with pytest.raises(BadRequestError):
        await svc.update_project(
            bad_project_id, SEED_OWNER_ID, UpdateProjectRequest(name="Valid")
        )

    with pytest.raises(BadRequestError):
        await svc.delete_project(bad_project_id)

    with pytest.raises(BadRequestError):
        await svc.list_members(bad_project_id)

    with pytest.raises(BadRequestError):
        await svc.add_member(
            bad_project_id, AddProjectMemberRequest(email="collab@pucket.dev")
        )

    with pytest.raises(BadRequestError):
        await svc.remove_member(bad_project_id, SEED_COLLAB_ID)

    repo_spy.get_project.assert_not_called()
    repo_spy.delete_project.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "description"),
    [
        ("", None),
        ("   ", None),
        ("a" * 101, None),
        ("Valid Name", "x" * 501),
    ],
)
async def test_create_and_update_project_validate_name_and_description(
    project_repo: MockProjectRepository,
    auth_repo: MockAuthRepository,
    name: str,
    description: str | None,
):
    repo_spy = MagicMock(wraps=project_repo)
    svc = ProjectService(repo_spy, auth_repo)

    with pytest.raises(BadRequestError):
        await svc.create_project(
            owner_id=SEED_OWNER_ID,
            request=CreateProjectRequest.model_construct(
                name=name, description=description
            ),
        )

    with pytest.raises(BadRequestError):
        await svc.update_project(
            project_id=SEED_PROJECT_ID,
            user_id=SEED_OWNER_ID,
            request=UpdateProjectRequest.model_construct(
                name=name, description=description
            ),
        )

    repo_spy.create_project.assert_not_called()
    repo_spy.update_project.assert_not_called()


@pytest.mark.asyncio
async def test_add_member_validates_and_normalizes_email_directly(
    monkeypatch: pytest.MonkeyPatch,
    project_repo: MockProjectRepository,
    auth_repo: MockAuthRepository,
):
    new_user = await auth_repo.create_user(
        email="straße@example.com",
        password_hash="hashed-password",
        full_name="Direct User",
    )
    get_by_email_spy = AsyncMock(wraps=auth_repo.get_by_email)
    monkeypatch.setattr(auth_repo, "get_by_email", get_by_email_spy)
    svc = ProjectService(project_repo, auth_repo)

    with pytest.raises(BadRequestError):
        await svc.add_member(
            SEED_PROJECT_ID,
            AddProjectMemberRequest.model_construct(email="not-an-email"),
        )
    get_by_email_spy.assert_not_awaited()

    added = await svc.add_member(
        SEED_PROJECT_ID,
        AddProjectMemberRequest.model_construct(email="  Straße@Example.COM  "),
    )
    assert added.user_id == new_user.id
    get_by_email_spy.assert_awaited_once_with("strasse@example.com")


@pytest.mark.asyncio
async def test_add_member_rejects_inactive_user_without_mutating(
    monkeypatch: pytest.MonkeyPatch,
    project_repo: MockProjectRepository,
    auth_repo: MockAuthRepository,
):
    created_user = await auth_repo.create_user(
        email="inactive@example.com",
        password_hash="hashed-password",
        full_name="Inactive User",
    )
    inactive_user = replace(created_user, is_active=False)
    monkeypatch.setattr(
        auth_repo, "get_by_email", AsyncMock(return_value=inactive_user)
    )
    repo_spy = MagicMock(wraps=project_repo)
    svc = ProjectService(repo_spy, auth_repo)

    with pytest.raises(ConflictError, match="inactive"):
        await svc.add_member(
            SEED_PROJECT_ID,
            AddProjectMemberRequest(email="inactive@example.com"),
        )

    repo_spy.add_member.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "repo_error",
    [
        DuplicateEntityError("already member"),
        DuplicateMemberError("already member"),
    ],
)
async def test_add_member_maps_duplicate_repository_error_to_conflict(
    project_repo: MockProjectRepository,
    auth_repo: MockAuthRepository,
    repo_error: Exception,
):
    await auth_repo.create_user(
        email="race-member@example.com",
        password_hash="hashed-password",
    )
    repo_spy = MagicMock(wraps=project_repo)
    repo_spy.get_member.return_value = None
    repo_spy.add_member.side_effect = repo_error
    svc = ProjectService(repo_spy, auth_repo)

    with pytest.raises(ConflictError, match="already a member"):
        await svc.add_member(
            SEED_PROJECT_ID,
            AddProjectMemberRequest(email="race-member@example.com"),
        )


@pytest.mark.asyncio
async def test_add_member_does_not_mask_generic_value_error_as_conflict(
    project_repo: MockProjectRepository,
    auth_repo: MockAuthRepository,
):
    await auth_repo.create_user(
        email="bug-member@example.com",
        password_hash="hashed-password",
    )
    repo_spy = MagicMock(wraps=project_repo)
    repo_spy.get_member.return_value = None
    repo_spy.add_member.side_effect = ValueError("unexpected repo bug")
    svc = ProjectService(repo_spy, auth_repo)

    with pytest.raises(ValueError, match="unexpected repo bug"):
        await svc.add_member(
            SEED_PROJECT_ID,
            AddProjectMemberRequest(email="bug-member@example.com"),
        )


@pytest.mark.asyncio
async def test_update_project_can_clear_description_and_preserve_omitted_fields(
    service: ProjectService,
):
    # Updating only name keeps the existing description intact
    renamed = await service.update_project(
        project_id=SEED_PROJECT_ID,
        user_id=SEED_OWNER_ID,
        request=UpdateProjectRequest(name="Pucket Only Name"),
    )
    assert renamed.name == "Pucket Only Name"
    assert renamed.description == "Default seeded project"

    # Explicitly setting description=None clears it while preserving name
    cleared = await service.update_project(
        project_id=SEED_PROJECT_ID,
        user_id=SEED_OWNER_ID,
        request=UpdateProjectRequest(description=None),
    )
    assert cleared.name == "Pucket Only Name"
    assert cleared.description is None


@pytest.mark.asyncio
async def test_update_project_noop_does_not_bump_updated_at(
    project_repo: MockProjectRepository,
    service: ProjectService,
):
    before = project_repo.get_project(SEED_PROJECT_ID)
    assert before is not None

    unchanged = await service.update_project(
        project_id=SEED_PROJECT_ID,
        user_id=SEED_OWNER_ID,
        request=UpdateProjectRequest(
            name=before.name,
            description=before.description,
        ),
    )

    assert unchanged.updated_at == before.updated_at


@pytest.mark.asyncio
async def test_update_project_rejects_empty_or_null_name_direct_calls(
    project_repo: MockProjectRepository,
    auth_repo: MockAuthRepository,
):
    repo_spy = MagicMock(wraps=project_repo)
    svc = ProjectService(repo_spy, auth_repo)

    with pytest.raises(BadRequestError):
        await svc.update_project(
            project_id=SEED_PROJECT_ID,
            user_id=SEED_OWNER_ID,
            request=UpdateProjectRequest.model_construct(),
        )

    with pytest.raises(BadRequestError):
        await svc.update_project(
            project_id=SEED_PROJECT_ID,
            user_id=SEED_OWNER_ID,
            request=UpdateProjectRequest.model_construct(name=None),
        )

    repo_spy.get_project.assert_not_called()
    repo_spy.update_project.assert_not_called()
