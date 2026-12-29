from typing import List
import logging
from uuid import UUID

from app.interfaces.repositories.errors import DuplicateEntityError
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.interfaces.security.auth_security import ClockProtocol
from app.interfaces.services.project_service import ProjectServiceProtocol
from app.models.project import ProjectRecord
from app.models.sentinel import UNSET
from app.schemas.common import CursorPaginatedResponse
from app.schemas.projects import (
    AddProjectMemberRequest,
    CreateProjectRequest,
    DeleteProjectResponse,
    ProjectMemberResponse,
    ProjectResponse,
    ProjectRole,
    RemoveProjectMemberResponse,
    UpdateProjectRequest,
)
from app.security.clock import SystemClock
from app.services.errors import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
)
from app.services.project_authorizer import ProjectAuthorizer
from app.services.validators import (
    validate_email,
    validate_non_blank_str,
    validate_uuid,
)

_MAX_PROJECT_NAME_LENGTH = 100
_MAX_PROJECT_DESCRIPTION_LENGTH = 500
logger = logging.getLogger(__name__)


class ProjectService(ProjectServiceProtocol):
    """Production project service coordinating projects and RBAC via UnitOfWork."""

    def __init__(
        self,
        uow: UnitOfWorkProtocol,
        authorizer: ProjectAuthorizer | None = None,
        clock: ClockProtocol | None = None,
    ) -> None:
        self._uow = uow
        self._authorizer = authorizer or ProjectAuthorizer()
        self._clock: ClockProtocol = clock or SystemClock()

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
        owner_id = validate_uuid(owner_id, "Owner ID")
        name = self._validate_name(request.name)
        description = self._validate_description(request.description)

        async with self._uow:
            project = await self._uow.projects.create_project(
                name=name,
                owner_id=owner_id,
                description=description,
                created_at=self._clock.now(),
            )
        logger.info("Project created: project_id=%s owner_id=%s", project.id, owner_id)
        return self._to_project_response(project, ProjectRole.OWNER)

    @staticmethod
    def _validate_cursor(cursor: str | None) -> str | None:
        if cursor is not None and (not isinstance(cursor, str) or not cursor):
            raise BadRequestError("Cursor must be a non-empty string.")
        return cursor

    @staticmethod
    def _validate_limit(limit: int) -> int:
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= 100
        ):
            raise BadRequestError("Limit must be between 1 and 100.")
        return limit

    async def list_user_projects(
        self,
        user_id: UUID,
        *,
        cursor: str | None = None,
        limit: int = 50,
    ) -> CursorPaginatedResponse[ProjectResponse]:
        user_id = validate_uuid(user_id, "User ID")
        cursor = self._validate_cursor(cursor)
        limit = self._validate_limit(limit)

        async with self._uow:
            try:
                pairs, next_cursor = await self._uow.projects.list_projects_for_user(
                    user_id, cursor=cursor, limit=limit
                )
            except ValueError as exc:
                raise BadRequestError(str(exc)) from exc
        return CursorPaginatedResponse(
            items=[self._to_project_response(proj, role) for proj, role in pairs],
            next_cursor=next_cursor,
        )

    async def get_project(self, project_id: UUID, user_id: UUID) -> ProjectResponse:
        project_id = validate_uuid(project_id, "Project ID")
        user_id = validate_uuid(user_id, "User ID")

        async with self._uow:
            project, member = await self._authorizer.authorize_in_tx(
                self._uow.projects,
                project_id=project_id,
                actor_id=user_id,
                min_role=ProjectRole.COLLABORATOR,
            )
        return self._to_project_response(project, member.role)

    async def update_project(
        self, project_id: UUID, user_id: UUID, request: UpdateProjectRequest
    ) -> ProjectResponse:
        project_id = validate_uuid(project_id, "Project ID")
        user_id = validate_uuid(user_id, "User ID")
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

        async with self._uow:
            _, member = await self._authorizer.authorize_in_tx(
                self._uow.projects,
                project_id=project_id,
                actor_id=user_id,
                min_role=ProjectRole.OWNER,
            )
            updated = await self._uow.projects.update_project(
                project_id=project_id,
                name=name,
                description=description,
                updated_at=self._clock.now(),
            )
            if updated is None:
                raise NotFoundError(f"Project '{project_id}' not found.")

        logger.info(
            "Project updated: project_id=%s actor_id=%s fields=%s",
            project_id,
            user_id,
            sorted(fields_set),
        )
        return self._to_project_response(updated, member.role)

    async def delete_project(
        self, project_id: UUID, actor_id: UUID
    ) -> DeleteProjectResponse:
        project_id = validate_uuid(project_id, "Project ID")
        actor_id = validate_uuid(actor_id, "Actor ID")

        async with self._uow:
            await self._authorizer.authorize_in_tx(
                self._uow.projects,
                project_id=project_id,
                actor_id=actor_id,
                min_role=ProjectRole.OWNER,
            )
            if not await self._uow.projects.delete_project(project_id):
                raise NotFoundError(f"Project '{project_id}' not found.")

        logger.info("Project deleted: project_id=%s actor_id=%s", project_id, actor_id)
        return DeleteProjectResponse(project_id=project_id)

    async def list_members(
        self,
        project_id: UUID,
        actor_id: UUID,
        *,
        cursor: str | None = None,
        limit: int = 50,
    ) -> CursorPaginatedResponse[ProjectMemberResponse]:
        project_id = validate_uuid(project_id, "Project ID")
        actor_id = validate_uuid(actor_id, "Actor ID")
        cursor = self._validate_cursor(cursor)
        limit = self._validate_limit(limit)

        async with self._uow:
            await self._authorizer.authorize_in_tx(
                self._uow.projects,
                project_id=project_id,
                actor_id=actor_id,
                min_role=ProjectRole.COLLABORATOR,
            )
            try:
                members, next_cursor = await self._uow.projects.list_members(
                    project_id, cursor=cursor, limit=limit
                )
            except ValueError as exc:
                raise BadRequestError(str(exc)) from exc
            users_by_id = await self._uow.auth.get_by_ids(
                [member.user_id for member in members]
            )
            items: List[ProjectMemberResponse] = []
            for member in members:
                user = users_by_id.get(member.user_id)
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

        return CursorPaginatedResponse(items=items, next_cursor=next_cursor)

    async def add_member(
        self, project_id: UUID, actor_id: UUID, request: AddProjectMemberRequest
    ) -> ProjectMemberResponse:
        project_id = validate_uuid(project_id, "Project ID")
        actor_id = validate_uuid(actor_id, "Actor ID")
        email = validate_email(request.email)

        async with self._uow:
            await self._authorizer.authorize_in_tx(
                self._uow.projects,
                project_id=project_id,
                actor_id=actor_id,
                min_role=ProjectRole.OWNER,
            )
            user = await self._uow.auth.get_by_email(email)
            if user is None:
                raise NotFoundError(f"User with email '{email}' not found.")
            if not user.is_active:
                raise ConflictError("Cannot add an inactive user to a project.")

            if await self._uow.projects.get_member(project_id, user.id) is not None:
                raise ConflictError("User is already a member of this project.")

            try:
                member = await self._uow.projects.add_member(
                    project_id,
                    user.id,
                    ProjectRole.COLLABORATOR,
                    joined_at=self._clock.now(),
                )
            except DuplicateEntityError as exc:
                raise ConflictError(
                    "User is already a member of this project."
                ) from exc

        logger.info(
            "Project member added: project_id=%s actor_id=%s target_user_id=%s",
            project_id,
            actor_id,
            user.id,
        )
        return ProjectMemberResponse(
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=member.role,
            joined_at=member.joined_at,
        )

    async def remove_member(
        self, project_id: UUID, actor_id: UUID, target_user_id: UUID
    ) -> RemoveProjectMemberResponse:
        project_id = validate_uuid(project_id, "Project ID")
        actor_id = validate_uuid(actor_id, "Actor ID")
        target_user_id = validate_uuid(target_user_id, "Target user ID")

        async with self._uow:
            project, _ = await self._authorizer.authorize_in_tx(
                self._uow.projects,
                project_id=project_id,
                actor_id=actor_id,
                min_role=ProjectRole.OWNER,
            )
            if target_user_id == project.owner_id:
                raise ForbiddenError("Cannot remove the project owner.")

            if not await self._uow.projects.remove_member(project_id, target_user_id):
                raise NotFoundError("Member not found in this project.")

        logger.info(
            "Project member removed: project_id=%s actor_id=%s target_user_id=%s",
            project_id,
            actor_id,
            target_user_id,
        )
        return RemoveProjectMemberResponse(user_id=target_user_id)
