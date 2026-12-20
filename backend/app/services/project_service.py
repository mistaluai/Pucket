from typing import List
from uuid import UUID

from app.interfaces.repositories.auth_repository import UserRepositoryProtocol
from app.interfaces.services.project_service import ProjectServiceProtocol
from app.repositories.mock.project_mock_repository import MockProjectRepository
from app.schemas.common import ListResponse
from app.schemas.projects import (
    AddProjectMemberRequest,
    CreateProjectRequest,
    ProjectMemberResponse,
    ProjectResponse,
    ProjectRole,
    UpdateProjectRequest,
    DeleteProjectResponse,
    RemoveProjectMemberResponse,
)
from app.services.errors import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
)
from app.services.validators import validate_email, validate_non_blank_str
from app.interfaces.repositories.errors import DuplicateEntityError
from app.models.project import ProjectRecord
from app.models.sentinel import UNSET

_MAX_PROJECT_NAME_LENGTH = 100
_MAX_PROJECT_DESCRIPTION_LENGTH = 500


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
    def _validate_name(name: str) -> str:
        cleaned = validate_non_blank_str(name, "Project name")
        if len(cleaned) > _MAX_PROJECT_NAME_LENGTH:
            raise BadRequestError(
                f"Project name must be at most {_MAX_PROJECT_NAME_LENGTH} characters."
            )
        return cleaned

    @staticmethod
    def _validate_description(description: str | None) -> str | None:
        if description is None:
            return None
        if not isinstance(description, str):
            raise BadRequestError("Project description must be a string.")
        if len(description) > _MAX_PROJECT_DESCRIPTION_LENGTH:
            raise BadRequestError(
                "Project description must be at most "
                f"{_MAX_PROJECT_DESCRIPTION_LENGTH} characters."
            )
        return description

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
        name = self._validate_name(request.name)
        description = self._validate_description(request.description)
        project = self._project_repo.create_project(
            name=name,
            owner_id=owner_id,
            description=description,
        )
        return self._to_project_response(project, ProjectRole.OWNER)

    async def list_user_projects(self, user_id: UUID) -> ListResponse[ProjectResponse]:
        pairs = self._project_repo.list_projects_for_user(user_id)
        return ListResponse(
            items=[self._to_project_response(proj, role) for proj, role in pairs]
        )

    async def get_project(self, project_id: str, user_id: UUID) -> ProjectResponse:
        project_id = validate_non_blank_str(project_id, "Project ID")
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
        project_id = validate_non_blank_str(project_id, "Project ID")
        fields_set = request.model_fields_set
        if not fields_set:
            raise BadRequestError(
                "At least one of 'name' or 'description' must be provided."
            )

        if "name" in fields_set:
            if request.name is None:
                raise BadRequestError("Project name cannot be null.")
            name: str | None = self._validate_name(request.name)
        else:
            name = None

        description = (
            self._validate_description(request.description)
            if "description" in fields_set
            else UNSET
        )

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
            name=name,
            description=description,
        )
        if updated is None:
            raise NotFoundError(f"Project '{project_id}' not found.")

        return self._to_project_response(updated, member.role)

    async def delete_project(self, project_id: str) -> DeleteProjectResponse:
        project_id = validate_non_blank_str(project_id, "Project ID")
        if not self._project_repo.delete_project(project_id):
            raise NotFoundError(f"Project '{project_id}' not found.")
        return DeleteProjectResponse(project_id=project_id)

    async def list_members(
        self, project_id: str
    ) -> ListResponse[ProjectMemberResponse]:
        project_id = validate_non_blank_str(project_id, "Project ID")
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
        project_id = validate_non_blank_str(project_id, "Project ID")
        email = validate_email(request.email)

        if self._project_repo.get_project(project_id) is None:
            raise NotFoundError(f"Project '{project_id}' not found.")

        user = self._users.get_by_email(email)
        if user is None:
            raise NotFoundError(f"User with email '{email}' not found.")
        if not user.is_active:
            raise ConflictError("Cannot add an inactive user to a project.")

        if self._project_repo.get_member(project_id, user.id) is not None:
            raise ConflictError("User is already a member of this project.")

        try:
            member = self._project_repo.add_member(
                project_id, user.id, ProjectRole.COLLABORATOR
            )
        except DuplicateEntityError as exc:
            raise ConflictError("User is already a member of this project.") from exc

        return ProjectMemberResponse(
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=member.role,
            joined_at=member.joined_at,
        )

    async def remove_member(
        self, project_id: str, target_user_id: UUID
    ) -> RemoveProjectMemberResponse:
        project_id = validate_non_blank_str(project_id, "Project ID")
        project = self._project_repo.get_project(project_id)
        if project is None:
            raise NotFoundError(f"Project '{project_id}' not found.")

        if target_user_id == project.owner_id:
            raise ForbiddenError("Cannot remove the project owner.")

        if not self._project_repo.remove_member(project_id, target_user_id):
            raise NotFoundError("Member not found in this project.")

        return RemoveProjectMemberResponse(user_id=target_user_id)
