from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.dependencies import (
    get_current_user,
    get_project_service,
    require_project_role,
)
from app.interfaces.services.project_service import ProjectServiceProtocol
from app.models.auth import UserRecord
from app.models.project import ProjectMemberRecord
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

router = APIRouter(prefix="/projects", tags=["projects"])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=ProjectResponse)
async def create_project(
    body: CreateProjectRequest,
    current_user: UserRecord = Depends(get_current_user),
    service: ProjectServiceProtocol = Depends(get_project_service),
) -> ProjectResponse:
    return await service.create_project(owner_id=current_user.id, request=body)


@router.get("", response_model=CursorPaginatedResponse[ProjectResponse])
async def list_my_projects(
    cursor: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: UserRecord = Depends(get_current_user),
    service: ProjectServiceProtocol = Depends(get_project_service),
) -> CursorPaginatedResponse[ProjectResponse]:
    return await service.list_user_projects(
        user_id=current_user.id, cursor=cursor, limit=limit
    )


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    project_id: UUID,
    member: ProjectMemberRecord = Depends(
        require_project_role(ProjectRole.COLLABORATOR)
    ),
    service: ProjectServiceProtocol = Depends(get_project_service),
) -> ProjectResponse:
    return await service.get_project(project_id=project_id, user_id=member.user_id)


@router.patch("/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_id: UUID,
    body: UpdateProjectRequest,
    member: ProjectMemberRecord = Depends(require_project_role(ProjectRole.OWNER)),
    service: ProjectServiceProtocol = Depends(get_project_service),
) -> ProjectResponse:
    return await service.update_project(
        project_id=project_id, user_id=member.user_id, request=body
    )


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_200_OK,
    response_model=DeleteProjectResponse,
)
async def delete_project(
    project_id: UUID,
    member: ProjectMemberRecord = Depends(require_project_role(ProjectRole.OWNER)),
    service: ProjectServiceProtocol = Depends(get_project_service),
) -> DeleteProjectResponse:
    return await service.delete_project(project_id=project_id, actor_id=member.user_id)


# --- Project Collaborators ---


@router.get(
    "/{project_id}/members",
    response_model=CursorPaginatedResponse[ProjectMemberResponse],
)
async def list_project_members(
    project_id: UUID,
    cursor: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    member: ProjectMemberRecord = Depends(
        require_project_role(ProjectRole.COLLABORATOR)
    ),
    service: ProjectServiceProtocol = Depends(get_project_service),
) -> CursorPaginatedResponse[ProjectMemberResponse]:
    return await service.list_members(
        project_id=project_id, actor_id=member.user_id, cursor=cursor, limit=limit
    )


@router.post(
    "/{project_id}/members",
    status_code=status.HTTP_201_CREATED,
    response_model=ProjectMemberResponse,
)
async def add_project_member(
    project_id: UUID,
    body: AddProjectMemberRequest,
    member: ProjectMemberRecord = Depends(require_project_role(ProjectRole.OWNER)),
    service: ProjectServiceProtocol = Depends(get_project_service),
) -> ProjectMemberResponse:
    return await service.add_member(
        project_id=project_id, actor_id=member.user_id, request=body
    )


@router.delete(
    "/{project_id}/members/{user_id}",
    status_code=status.HTTP_200_OK,
    response_model=RemoveProjectMemberResponse,
)
async def remove_project_member(
    project_id: UUID,
    user_id: UUID,
    member: ProjectMemberRecord = Depends(require_project_role(ProjectRole.OWNER)),
    service: ProjectServiceProtocol = Depends(get_project_service),
) -> RemoveProjectMemberResponse:
    return await service.remove_member(
        project_id=project_id, actor_id=member.user_id, target_user_id=user_id
    )
