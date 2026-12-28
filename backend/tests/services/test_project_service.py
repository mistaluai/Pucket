from dataclasses import replace
from typing import Any, cast
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.dependencies import (
    get_auth_repository,
    get_project_authorizer,
    get_project_repository,
    get_project_service,
    get_unit_of_work,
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
from app.repositories.mock.unit_of_work import MockUnitOfWork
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
    return ProjectService(MockUnitOfWork(auth=auth_repo, projects=project_repo))


def test_dependency_injection_wires_per_request_uow_and_shared_authorizer():
    uow_a = get_unit_of_work()
    uow_b = get_unit_of_work()
    authorizer = get_project_authorizer()
    svc_a = get_project_service(uow=uow_a, authorizer=authorizer)
    svc_b = get_project_service(uow=uow_b, authorizer=authorizer)

    assert isinstance(svc_a, ProjectService)
    assert isinstance(svc_b, ProjectService)
    assert uow_a is not uow_b
    assert svc_a._uow is uow_a
    assert svc_b._uow is uow_b
    assert svc_a._uow.projects is get_project_repository()
    assert svc_a._uow.auth is get_auth_repository()
    assert svc_a._authorizer is authorizer
    assert svc_b._authorizer is authorizer
    assert svc_a._clock is svc_b._clock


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

    deleted = await service.delete_project(created.id, actor_id=SEED_OWNER_ID)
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
async def test_project_service_enforces_rbac_on_direct_service_calls(
    service: ProjectService,
):
    outsider_id = uuid4()
    missing_project_id = uuid4()

    # Collaborator can list members, but cannot delete project or mutate members
    members = await service.list_members(SEED_PROJECT_ID, actor_id=SEED_COLLAB_ID)
    assert len(members.items) == 2

    with pytest.raises(ForbiddenError):
        await service.delete_project(SEED_PROJECT_ID, actor_id=SEED_COLLAB_ID)
    with pytest.raises(ForbiddenError):
        await service.add_member(
            SEED_PROJECT_ID,
            actor_id=SEED_COLLAB_ID,
            request=AddProjectMemberRequest(email="owner@pucket.dev"),
        )
    with pytest.raises(ForbiddenError):
        await service.remove_member(
            SEED_PROJECT_ID, actor_id=SEED_COLLAB_ID, target_user_id=SEED_OWNER_ID
        )

    # Non-member is rejected with 403 across all project-scoped methods
    with pytest.raises(ForbiddenError):
        await service.list_members(SEED_PROJECT_ID, actor_id=outsider_id)
    with pytest.raises(ForbiddenError):
        await service.delete_project(SEED_PROJECT_ID, actor_id=outsider_id)
    with pytest.raises(ForbiddenError):
        await service.add_member(
            SEED_PROJECT_ID,
            actor_id=outsider_id,
            request=AddProjectMemberRequest(email="collab@pucket.dev"),
        )
    with pytest.raises(ForbiddenError):
        await service.remove_member(
            SEED_PROJECT_ID, actor_id=outsider_id, target_user_id=SEED_COLLAB_ID
        )

    # Missing project raises 404
    with pytest.raises(NotFoundError):
        await service.list_members(missing_project_id, actor_id=SEED_OWNER_ID)
    with pytest.raises(NotFoundError):
        await service.delete_project(missing_project_id, actor_id=SEED_OWNER_ID)
    with pytest.raises(NotFoundError):
        await service.add_member(
            missing_project_id,
            actor_id=SEED_OWNER_ID,
            request=AddProjectMemberRequest(email="collab@pucket.dev"),
        )
    with pytest.raises(NotFoundError):
        await service.remove_member(
            missing_project_id, actor_id=SEED_OWNER_ID, target_user_id=SEED_COLLAB_ID
        )


@pytest.mark.asyncio
async def test_members_lifecycle_uses_user_repository_protocol_methods(
    monkeypatch: pytest.MonkeyPatch,
    project_repo: MockProjectRepository,
    auth_repo: MockAuthRepository,
    service: ProjectService,
):
    new_user = await auth_repo.create_user(
        email="member@example.com",
        password_hash="hashed-password",
        full_name="New Member",
    )
    get_by_email_spy = AsyncMock(wraps=auth_repo.get_by_email)
    get_by_ids_spy = AsyncMock(wraps=auth_repo.get_by_ids)
    monkeypatch.setattr(auth_repo, "get_by_email", get_by_email_spy)
    monkeypatch.setattr(auth_repo, "get_by_ids", get_by_ids_spy)

    added = await service.add_member(
        SEED_PROJECT_ID,
        actor_id=SEED_OWNER_ID,
        request=AddProjectMemberRequest(email="member@example.com"),
    )
    assert added.user_id == new_user.id
    assert added.role == ProjectRole.COLLABORATOR
    get_by_email_spy.assert_awaited_once_with("member@example.com")

    members = await service.list_members(SEED_PROJECT_ID, actor_id=SEED_OWNER_ID)
    assert new_user.id in [member.user_id for member in members.items]
    get_by_ids_spy.assert_awaited_once()

    with pytest.raises(ConflictError):
        await service.add_member(
            SEED_PROJECT_ID,
            actor_id=SEED_OWNER_ID,
            request=AddProjectMemberRequest(email="member@example.com"),
        )

    with pytest.raises(ForbiddenError):
        await service.remove_member(
            SEED_PROJECT_ID, actor_id=SEED_OWNER_ID, target_user_id=SEED_OWNER_ID
        )

    removed = await service.remove_member(
        SEED_PROJECT_ID, actor_id=SEED_OWNER_ID, target_user_id=new_user.id
    )
    assert removed == RemoveProjectMemberResponse(status="removed", user_id=new_user.id)

    with pytest.raises(NotFoundError):
        await service.remove_member(
            SEED_PROJECT_ID, actor_id=SEED_OWNER_ID, target_user_id=new_user.id
        )

    assert await project_repo.get_member(SEED_PROJECT_ID, SEED_COLLAB_ID) is not None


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
    before = await project_repo.get_project(SEED_PROJECT_ID)
    assert before is not None

    with pytest.raises(ForbiddenError):
        await service.update_project(
            project_id=SEED_PROJECT_ID,
            user_id=actor_id,
            request=UpdateProjectRequest(name="Hijacked", description="Bad"),
        )

    after = await project_repo.get_project(SEED_PROJECT_ID)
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
    monkeypatch: pytest.MonkeyPatch,
    project_repo: MockProjectRepository,
    service: ProjectService,
    blank: str,
):
    get_project_spy = AsyncMock(wraps=project_repo.get_project)
    delete_project_spy = AsyncMock(wraps=project_repo.delete_project)
    monkeypatch.setattr(project_repo, "get_project", get_project_spy)
    monkeypatch.setattr(project_repo, "delete_project", delete_project_spy)
    bad_project_id = cast(Any, blank)

    with pytest.raises(BadRequestError):
        await service.get_project(bad_project_id, SEED_OWNER_ID)

    with pytest.raises(BadRequestError):
        await service.update_project(
            bad_project_id, SEED_OWNER_ID, UpdateProjectRequest(name="Valid")
        )

    with pytest.raises(BadRequestError):
        await service.delete_project(bad_project_id, actor_id=SEED_OWNER_ID)

    with pytest.raises(BadRequestError):
        await service.list_members(bad_project_id, actor_id=SEED_OWNER_ID)

    with pytest.raises(BadRequestError):
        await service.add_member(
            bad_project_id,
            actor_id=SEED_OWNER_ID,
            request=AddProjectMemberRequest(email="collab@pucket.dev"),
        )

    with pytest.raises(BadRequestError):
        await service.remove_member(
            bad_project_id, actor_id=SEED_OWNER_ID, target_user_id=SEED_COLLAB_ID
        )

    get_project_spy.assert_not_awaited()
    delete_project_spy.assert_not_awaited()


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
    monkeypatch: pytest.MonkeyPatch,
    project_repo: MockProjectRepository,
    service: ProjectService,
    name: str,
    description: str | None,
):
    create_spy = AsyncMock(wraps=project_repo.create_project)
    update_spy = AsyncMock(wraps=project_repo.update_project)
    monkeypatch.setattr(project_repo, "create_project", create_spy)
    monkeypatch.setattr(project_repo, "update_project", update_spy)

    with pytest.raises(BadRequestError):
        await service.create_project(
            owner_id=SEED_OWNER_ID,
            request=CreateProjectRequest.model_construct(
                name=name, description=description
            ),
        )

    with pytest.raises(BadRequestError):
        await service.update_project(
            project_id=SEED_PROJECT_ID,
            user_id=SEED_OWNER_ID,
            request=UpdateProjectRequest.model_construct(
                name=name, description=description
            ),
        )

    create_spy.assert_not_awaited()
    update_spy.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_member_validates_and_normalizes_email_directly(
    monkeypatch: pytest.MonkeyPatch,
    auth_repo: MockAuthRepository,
    service: ProjectService,
):
    new_user = await auth_repo.create_user(
        email="straße@example.com",
        password_hash="hashed-password",
        full_name="Direct User",
    )
    get_by_email_spy = AsyncMock(wraps=auth_repo.get_by_email)
    monkeypatch.setattr(auth_repo, "get_by_email", get_by_email_spy)

    with pytest.raises(BadRequestError):
        await service.add_member(
            SEED_PROJECT_ID,
            actor_id=SEED_OWNER_ID,
            request=AddProjectMemberRequest.model_construct(email="not-an-email"),
        )
    get_by_email_spy.assert_not_awaited()

    added = await service.add_member(
        SEED_PROJECT_ID,
        actor_id=SEED_OWNER_ID,
        request=AddProjectMemberRequest.model_construct(email="  Straße@Example.COM  "),
    )
    assert added.user_id == new_user.id
    get_by_email_spy.assert_awaited_once_with("strasse@example.com")


@pytest.mark.asyncio
async def test_add_member_rejects_inactive_user_without_mutating(
    monkeypatch: pytest.MonkeyPatch,
    project_repo: MockProjectRepository,
    auth_repo: MockAuthRepository,
    service: ProjectService,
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
    add_member_spy = AsyncMock(wraps=project_repo.add_member)
    monkeypatch.setattr(project_repo, "add_member", add_member_spy)

    with pytest.raises(ConflictError, match="inactive"):
        await service.add_member(
            SEED_PROJECT_ID,
            actor_id=SEED_OWNER_ID,
            request=AddProjectMemberRequest(email="inactive@example.com"),
        )

    add_member_spy.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "repo_error",
    [
        DuplicateEntityError("already member"),
        DuplicateMemberError("already member"),
    ],
)
async def test_add_member_maps_duplicate_repository_error_to_conflict(
    monkeypatch: pytest.MonkeyPatch,
    project_repo: MockProjectRepository,
    auth_repo: MockAuthRepository,
    service: ProjectService,
    repo_error: Exception,
):
    await auth_repo.create_user(
        email="race-member@example.com",
        password_hash="hashed-password",
    )
    monkeypatch.setattr(project_repo, "add_member", AsyncMock(side_effect=repo_error))

    with pytest.raises(ConflictError, match="already a member"):
        await service.add_member(
            SEED_PROJECT_ID,
            actor_id=SEED_OWNER_ID,
            request=AddProjectMemberRequest(email="race-member@example.com"),
        )


@pytest.mark.asyncio
async def test_add_member_does_not_mask_generic_value_error_as_conflict(
    monkeypatch: pytest.MonkeyPatch,
    project_repo: MockProjectRepository,
    auth_repo: MockAuthRepository,
    service: ProjectService,
):
    await auth_repo.create_user(
        email="bug-member@example.com",
        password_hash="hashed-password",
    )
    monkeypatch.setattr(
        project_repo,
        "add_member",
        AsyncMock(side_effect=ValueError("unexpected repo bug")),
    )

    with pytest.raises(ValueError, match="unexpected repo bug"):
        await service.add_member(
            SEED_PROJECT_ID,
            actor_id=SEED_OWNER_ID,
            request=AddProjectMemberRequest(email="bug-member@example.com"),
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
    before = await project_repo.get_project(SEED_PROJECT_ID)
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
    monkeypatch: pytest.MonkeyPatch,
    project_repo: MockProjectRepository,
    service: ProjectService,
):
    get_project_spy = AsyncMock(wraps=project_repo.get_project)
    update_project_spy = AsyncMock(wraps=project_repo.update_project)
    monkeypatch.setattr(project_repo, "get_project", get_project_spy)
    monkeypatch.setattr(project_repo, "update_project", update_project_spy)

    with pytest.raises(BadRequestError):
        await service.update_project(
            project_id=SEED_PROJECT_ID,
            user_id=SEED_OWNER_ID,
            request=UpdateProjectRequest.model_construct(),
        )

    with pytest.raises(BadRequestError):
        await service.update_project(
            project_id=SEED_PROJECT_ID,
            user_id=SEED_OWNER_ID,
            request=UpdateProjectRequest.model_construct(name=None),
        )

    get_project_spy.assert_not_awaited()
    update_project_spy.assert_not_awaited()
