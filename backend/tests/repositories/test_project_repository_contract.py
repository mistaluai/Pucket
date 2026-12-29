from collections.abc import Callable
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest

from app.interfaces.repositories.errors import DuplicateEntityError
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.models.project import ProjectRole
from app.repositories.mock.project_mock_repository import MockProjectRepository
from app.repositories.mock.unit_of_work import MockUnitOfWork

UowFactory = Callable[[], UnitOfWorkProtocol]


class ProjectRepositoryContractTests:
    """Storage-agnostic contract tests for ProjectRepositoryProtocol + UnitOfWork.

    Subclasses provide ``uow_factory``, ``owner_id``, ``collab_id``, and
    ``other_user_id`` fixtures so the exact same suite runs against Mock and
    PostgreSQL backends.
    """

    # --- Projects CRUD & Deterministic Ordering ---

    @pytest.mark.asyncio
    async def test_create_get_and_list_projects_with_owner_membership_and_ordering(
        self,
        uow_factory: UowFactory,
        owner_id: UUID,
        collab_id: UUID,
        other_user_id: UUID,
    ) -> None:
        t1 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)

        async with uow_factory() as uow:
            p_later = await uow.projects.create_project(
                name="Later Project",
                owner_id=owner_id,
                description="Second",
                created_at=t2,
            )
            p_first = await uow.projects.create_project(
                name="First Project",
                owner_id=owner_id,
                description=None,
                created_at=t1,
            )
            p_shared = await uow.projects.create_project(
                name="Shared Project",
                owner_id=collab_id,
                created_at=t2,
            )
            await uow.projects.add_member(
                p_shared.id, owner_id, ProjectRole.COLLABORATOR, joined_at=t2
            )

        assert p_first.owner_id == owner_id
        assert p_first.created_at == t1
        assert p_first.updated_at == t1

        async with uow_factory() as uow:
            fetched = await uow.projects.get_project(p_first.id)
            missing = await uow.projects.get_project(uuid4())
            owner_membership = await uow.projects.get_member(p_first.id, owner_id)
            owner_projects, owner_cursor = await uow.projects.list_projects_for_user(
                owner_id
            )
            outsider_projects, outsider_cursor = (
                await uow.projects.list_projects_for_user(other_user_id)
            )

        assert fetched == p_first
        assert missing is None
        assert owner_membership is not None
        assert owner_membership.role == ProjectRole.OWNER
        assert owner_cursor is None
        assert outsider_projects == []
        assert outsider_cursor is None

        # Verify cursor pagination across the 3 projects
        async with uow_factory() as uow:
            page1, c1 = await uow.projects.list_projects_for_user(owner_id, limit=2)
            assert len(page1) == 2 and c1 is not None
            page2, c2 = await uow.projects.list_projects_for_user(
                owner_id, cursor=c1, limit=2
            )
            assert len(page2) == 1 and c2 is None
        assert [p.id for p, _ in page1 + page2] == [p.id for p, _ in owner_projects]

        expected_t2_order = sorted(
            [p_later, p_shared], key=lambda item: (item.created_at, str(item.id))
        )
        assert [proj.id for proj, _ in owner_projects] == [
            p_first.id,
            expected_t2_order[0].id,
            expected_t2_order[1].id,
        ]
        role_by_id = {proj.id: role for proj, role in owner_projects}
        assert role_by_id == {
            p_first.id: ProjectRole.OWNER,
            p_later.id: ProjectRole.OWNER,
            p_shared.id: ProjectRole.COLLABORATOR,
        }

    @pytest.mark.asyncio
    async def test_update_project_handles_partial_fields_clear_description_and_noop(
        self,
        uow_factory: UowFactory,
        owner_id: UUID,
    ) -> None:
        t_create = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
        t_rename = datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc)
        t_clear = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)
        t_noop = datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc)

        async with uow_factory() as uow:
            created = await uow.projects.create_project(
                name="Initial",
                owner_id=owner_id,
                description="Keep me",
                created_at=t_create,
            )

        async with uow_factory() as uow:
            missing = await uow.projects.update_project(uuid4(), name="Missing")
            renamed = await uow.projects.update_project(
                created.id, name="Renamed", updated_at=t_rename
            )

        assert missing is None
        assert renamed is not None
        assert renamed.name == "Renamed"
        assert renamed.description == "Keep me"
        assert renamed.updated_at == t_rename

        async with uow_factory() as uow:
            cleared = await uow.projects.update_project(
                created.id, description=None, updated_at=t_clear
            )

        assert cleared is not None
        assert cleared.name == "Renamed"
        assert cleared.description is None
        assert cleared.updated_at == t_clear

        async with uow_factory() as uow:
            noop = await uow.projects.update_project(
                created.id, name="Renamed", description=None, updated_at=t_noop
            )

        assert noop is not None
        assert noop.updated_at == t_clear

    @pytest.mark.asyncio
    async def test_delete_project_removes_project_and_memberships(
        self,
        uow_factory: UowFactory,
        owner_id: UUID,
        collab_id: UUID,
    ) -> None:
        async with uow_factory() as uow:
            project = await uow.projects.create_project("Ephemeral", owner_id=owner_id)
            await uow.projects.add_member(
                project.id, collab_id, ProjectRole.COLLABORATOR
            )

        async with uow_factory() as uow:
            deleted_first = await uow.projects.delete_project(project.id)
            deleted_again = await uow.projects.delete_project(project.id)
            deleted_missing = await uow.projects.delete_project(uuid4())

        assert deleted_first is True
        assert deleted_again is False
        assert deleted_missing is False

        async with uow_factory() as uow:
            assert await uow.projects.get_project(project.id) is None
            assert await uow.projects.get_member(project.id, owner_id) is None
            assert await uow.projects.get_member(project.id, collab_id) is None
            assert await uow.projects.list_members(project.id) == ([], None)
            assert await uow.projects.list_projects_for_user(collab_id) == ([], None)

    # --- Memberships CRUD, Ordering & Uniqueness ---

    @pytest.mark.asyncio
    async def test_membership_lifecycle_ordering_duplicates_and_removal(
        self,
        uow_factory: UowFactory,
        owner_id: UUID,
        collab_id: UUID,
        other_user_id: UUID,
    ) -> None:
        t1 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)

        async with uow_factory() as uow:
            project = await uow.projects.create_project(
                "Team Project", owner_id=owner_id, created_at=t1
            )
            await uow.projects.add_member(
                project.id, collab_id, ProjectRole.COLLABORATOR, joined_at=t2
            )
            await uow.projects.add_member(
                project.id, other_user_id, ProjectRole.COLLABORATOR, joined_at=t2
            )

        with pytest.raises(DuplicateEntityError):
            async with uow_factory() as uow:
                await uow.projects.add_member(
                    project.id, collab_id, ProjectRole.COLLABORATOR
                )

        async with uow_factory() as uow:
            members, members_cursor = await uow.projects.list_members(project.id)
            assert members_cursor is None
            m_page1, mc1 = await uow.projects.list_members(project.id, limit=2)
            assert len(m_page1) == 2 and mc1 is not None
            m_page2, mc2 = await uow.projects.list_members(
                project.id, cursor=mc1, limit=2
            )
            assert len(m_page2) == 1 and mc2 is None
            assert [m.user_id for m in m_page1 + m_page2] == [
                m.user_id for m in members
            ]
            fetched = await uow.projects.get_member(project.id, collab_id)
            removed_first = await uow.projects.remove_member(project.id, collab_id)
            removed_again = await uow.projects.remove_member(project.id, collab_id)

        expected_t2_ids = sorted([collab_id, other_user_id], key=str)
        assert [m.user_id for m in members] == [owner_id, *expected_t2_ids]
        assert fetched is not None and fetched.role == ProjectRole.COLLABORATOR
        assert removed_first is True
        assert removed_again is False

        async with uow_factory() as uow:
            assert await uow.projects.get_member(project.id, collab_id) is None

    # --- UnitOfWork Transactional Rollback ---

    @pytest.mark.asyncio
    async def test_uow_rolls_back_project_and_member_mutations_on_exception(
        self,
        uow_factory: UowFactory,
        owner_id: UUID,
        collab_id: UUID,
        other_user_id: UUID,
    ) -> None:
        async with uow_factory() as uow:
            baseline = await uow.projects.create_project(
                "Baseline Project", owner_id=owner_id, description="Original"
            )
            await uow.projects.add_member(
                baseline.id, collab_id, ProjectRole.COLLABORATOR
            )

        with pytest.raises(RuntimeError, match="abort project transaction"):
            async with uow_factory() as uow:
                await uow.projects.create_project("Aborted Project", owner_id=owner_id)
                await uow.projects.update_project(baseline.id, name="Mutated")
                await uow.projects.remove_member(baseline.id, collab_id)
                await uow.projects.add_member(
                    baseline.id, other_user_id, ProjectRole.COLLABORATOR
                )
                raise RuntimeError("abort project transaction")

        async with uow_factory() as uow:
            projects, _ = await uow.projects.list_projects_for_user(owner_id)
            persisted = await uow.projects.get_project(baseline.id)
            members, _ = await uow.projects.list_members(baseline.id)

        assert [p.id for p, _ in projects] == [baseline.id]
        assert persisted is not None
        assert persisted.name == "Baseline Project"
        assert {m.user_id for m in members} == {owner_id, collab_id}


class TestMockProjectRepositoryContract(ProjectRepositoryContractTests):
    """Run the shared Project repository contract suite against MockProjectRepository."""

    @pytest.fixture()
    def uow_factory(self) -> UowFactory:
        repo = MockProjectRepository()
        return lambda: MockUnitOfWork(projects=repo)

    @pytest.fixture()
    def owner_id(self) -> UUID:
        return uuid4()

    @pytest.fixture()
    def collab_id(self) -> UUID:
        return uuid4()

    @pytest.fixture()
    def other_user_id(self) -> UUID:
        return uuid4()
