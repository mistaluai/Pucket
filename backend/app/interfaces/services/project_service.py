from typing import Protocol
from uuid import UUID

from app.schemas.common import CursorPaginatedResponse
from app.schemas.projects import (
    AddProjectMemberRequest,
    CreateProjectRequest,
    DeleteProjectResponse,
    ProjectMemberResponse,
    ProjectResponse,
    RemoveProjectMemberResponse,
    UpdateProjectRequest,
)


class ProjectServiceProtocol(Protocol):
    async def create_project(
        self, owner_id: UUID, request: CreateProjectRequest
    ) -> ProjectResponse: ...

    async def list_user_projects(
        self,
        user_id: UUID,
        *,
        cursor: str | None = None,
        limit: int = 50,
    ) -> CursorPaginatedResponse[ProjectResponse]: ...

    async def get_project(self, project_id: UUID, user_id: UUID) -> ProjectResponse: ...

    async def update_project(
        self, project_id: UUID, user_id: UUID, request: UpdateProjectRequest
    ) -> ProjectResponse: ...

    async def delete_project(
        self, project_id: UUID, actor_id: UUID
    ) -> DeleteProjectResponse: ...

    async def list_members(
        self,
        project_id: UUID,
        actor_id: UUID,
        *,
        cursor: str | None = None,
        limit: int = 50,
    ) -> CursorPaginatedResponse[ProjectMemberResponse]: ...

    async def add_member(
        self, project_id: UUID, actor_id: UUID, request: AddProjectMemberRequest
    ) -> ProjectMemberResponse: ...

    async def remove_member(
        self, project_id: UUID, actor_id: UUID, target_user_id: UUID
    ) -> RemoveProjectMemberResponse: ...
