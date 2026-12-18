from typing import List
from uuid import UUID

from interfaces.repositories.auth_repository import UserRepositoryProtocol
from interfaces.services.project_service import ProjectServiceProtocol
from repositories.mock.project_mock_repository import (
    MockProjectRepository,
    ProjectRecord,
)
from schemas.common import ListResponse
from schemas.projects import (
    AddProjectMemberRequest,
    CreateProjectRequest,
    ProjectMemberResponse,
    ProjectResponse,
    ProjectRole,
    UpdateProjectRequest,
)
from services.errors import ConflictError, ForbiddenError, NotFoundError


class ProjectService(ProjectServiceProtocol):
    """Production project service managing projects and collaborator memberships."""

    def __init__(
        self,
        project_repo: MockProjectRepository,
        users: UserRepositoryProtocol,
    ) -> None:
        self._project_repo = project_repo
        self._users = users

    @staticmethod
    def _to_project_response(
        project: ProjectRecord, role: ProjectRole
    ) -> ProjectResponse:
        return ProjectResponse(
            id=project.id,
            name=project.name,
            description=project.description,
            owner_id=project.owner_id,
            role=role,
            created_at=project.created_at,
            updated_at=project.updated_at,
        )

    async def create_project(
        self, owner_id: UUID, request: CreateProjectRequest
    ) -> ProjectResponse:
        project = self._project_repo.create_project(
            name=request.name,
            owner_id=owner_id,
            description=request.description,
        )
        return self._to_project_response(project, ProjectRole.OWNER)

    async def list_user_projects(self, user_id: UUID) -> ListResponse[ProjectResponse]:
        pairs = self._project_repo.list_projects_for_user(user_id)
        return ListResponse(
            items=[self._to_project_response(proj, role) for proj, role in pairs]
        )

    async def get_project(self, project_id: str, user_id: UUID) -> ProjectResponse:
        project = self._project_repo.get_project(project_id)
        if project is None:
            raise NotFoundError(f"Project '{project_id}' not found.")

        member = self._project_repo.get_member(project_id, user_id)
        if member is None:
            raise ForbiddenError("You do not have access to this project.")

        return self._to_project_response(project, member.role)

    async def update_project(
        self, project_id: str, user_id: UUID, request: UpdateProjectRequest
    ) -> ProjectResponse:
        project = self._project_repo.get_project(project_id)
        if project is None:
            raise NotFoundError(f"Project '{project_id}' not found.")

        member = self._project_repo.get_member(project_id, user_id)
        if member is None:
            raise ForbiddenError("You do not have access to this project.")
        if member.role != ProjectRole.OWNER:
            raise ForbiddenError("Only project owners can update this project.")

        updated = self._project_repo.update_project(
            project_id=project_id,
            name=request.name,
            description=request.description,
        )
        if updated is None:
            raise NotFoundError(f"Project '{project_id}' not found.")

        return self._to_project_response(updated, member.role)

    async def delete_project(self, project_id: str) -> dict[str, str]:
        if not self._project_repo.delete_project(project_id):
            raise NotFoundError(f"Project '{project_id}' not found.")
        return {"status": "deleted", "project_id": project_id}

    async def list_members(
        self, project_id: str
    ) -> ListResponse[ProjectMemberResponse]:
        if self._project_repo.get_project(project_id) is None:
            raise NotFoundError(f"Project '{project_id}' not found.")

        items: List[ProjectMemberResponse] = []
        for member in self._project_repo.list_members(project_id):
            user = self._users.get_by_id(member.user_id)
            if user is not None:
                items.append(
                    ProjectMemberResponse(
                        user_id=user.id,
                        email=user.email,
                        full_name=user.full_name,
                        role=member.role,
                        joined_at=member.joined_at,
                    )
                )
        return ListResponse(items=items)

    async def add_member(
        self, project_id: str, request: AddProjectMemberRequest
    ) -> ProjectMemberResponse:
        if self._project_repo.get_project(project_id) is None:
            raise NotFoundError(f"Project '{project_id}' not found.")

        user = self._users.get_by_email(request.email)
        if user is None:
            raise NotFoundError(f"User with email '{request.email}' not found.")

        if self._project_repo.get_member(project_id, user.id) is not None:
            raise ConflictError("User is already a member of this project.")

        member = self._project_repo.add_member(
            project_id, user.id, ProjectRole.COLLABORATOR
        )
        return ProjectMemberResponse(
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=member.role,
            joined_at=member.joined_at,
        )

    async def remove_member(
        self, project_id: str, target_user_id: UUID
    ) -> dict[str, str]:
        project = self._project_repo.get_project(project_id)
        if project is None:
            raise NotFoundError(f"Project '{project_id}' not found.")

        if target_user_id == project.owner_id:
            raise ForbiddenError("Cannot remove the project owner.")

        if not self._project_repo.remove_member(project_id, target_user_id):
            raise NotFoundError("Member not found in this project.")

        return {"status": "removed", "user_id": str(target_user_id)}
