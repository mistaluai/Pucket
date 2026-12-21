from uuid import UUID

from app.interfaces.repositories.project_repository import ProjectRepositoryProtocol
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.models.project import (
    ROLE_RANK,
    ProjectMemberRecord,
    ProjectRecord,
    ProjectRole,
)
from app.services.errors import ForbiddenError, NotFoundError


class ProjectAuthorizer:
    """Single RBAC authorization policy shared by routers and ProjectService."""

    async def authorize_in_tx(
        self,
        projects: ProjectRepositoryProtocol,
        project_id: UUID,
        actor_id: UUID,
        min_role: ProjectRole = ProjectRole.COLLABORATOR,
    ) -> tuple[ProjectRecord, ProjectMemberRecord]:
        """Enforce project existence and minimum role inside an active transaction."""
        project = await projects.get_project(project_id)
        if project is None:
            raise NotFoundError(f"Project '{project_id}' not found.")

        member = await projects.get_member(project_id, actor_id)
        if member is None:
            raise ForbiddenError("You are not a member of this project.")

        if ROLE_RANK[member.role] < ROLE_RANK[min_role]:
            raise ForbiddenError(
                f"Requires '{min_role.value}' role (your role: '{member.role.value}')."
            )

        return project, member

    async def authorize(
        self,
        uow: UnitOfWorkProtocol,
        project_id: UUID,
        actor_id: UUID,
        min_role: ProjectRole = ProjectRole.COLLABORATOR,
    ) -> tuple[ProjectRecord, ProjectMemberRecord]:
        """Enforce project existence and minimum role in its own UnitOfWork transaction."""
        async with uow:
            return await self.authorize_in_tx(
                uow.projects,
                project_id=project_id,
                actor_id=actor_id,
                min_role=min_role,
            )
