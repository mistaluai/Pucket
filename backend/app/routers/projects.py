from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, status

from core.dependencies import (
    get_current_user,
    get_project_service,
    require_project_role,
)
from interfaces.services.project_service import ProjectServiceProtocol
from repositories.mock.auth_mock_repository import UserRecord
from repositories.mock.project_mock_repository import ProjectMemberRecord
from schemas.projects import (
    AddProjectMemberRequest,
    CreateProjectRequest,
    ProjectMemberListResponse,
    ProjectMemberResponse,
    ProjectResponse,
    ProjectRole,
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


@router.get("", response_model=List[ProjectResponse])
async def list_my_projects(
    current_user: UserRecord = Depends(get_current_user),
    service: ProjectServiceProtocol = Depends(get_project_service),
) -> List[ProjectResponse]:
    return await service.list_user_projects(user_id=current_user.id)


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    project_id: str,
    member: ProjectMemberRecord = Depends(
        require_project_role(ProjectRole.COLLABORATOR)
    ),
    service: ProjectServiceProtocol = Depends(get_project_service),
) -> ProjectResponse:
    return await service.get_project(project_id=project_id, user_id=member.user_id)


@router.patch("/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_id: str,
    body: UpdateProjectRequest,
    member: ProjectMemberRecord = Depends(require_project_role(ProjectRole.OWNER)),
    service: ProjectServiceProtocol = Depends(get_project_service),
) -> ProjectResponse:
    return await service.update_project(
        project_id=project_id, user_id=member.user_id, request=body
    )


@router.delete("/{project_id}", status_code=status.HTTP_200_OK)
async def delete_project(
    project_id: str,
    _member: ProjectMemberRecord = Depends(require_project_role(ProjectRole.OWNER)),
    service: ProjectServiceProtocol = Depends(get_project_service),
) -> dict[str, str]:
    return await service.delete_project(project_id=project_id)


# --- Project Collaborators ---


@router.get("/{project_id}/members", response_model=ProjectMemberListResponse)
async def list_project_members(
    project_id: str,
    _member: ProjectMemberRecord = Depends(
        require_project_role(ProjectRole.COLLABORATOR)
    ),
    service: ProjectServiceProtocol = Depends(get_project_service),
) -> ProjectMemberListResponse:
    return await service.list_members(project_id=project_id)


@router.post(
    "/{project_id}/members",
    status_code=status.HTTP_201_CREATED,
    response_model=ProjectMemberResponse,
)
async def add_project_member(
    project_id: str,
    body: AddProjectMemberRequest,
    _member: ProjectMemberRecord = Depends(require_project_role(ProjectRole.OWNER)),
    service: ProjectServiceProtocol = Depends(get_project_service),
) -> ProjectMemberResponse:
    return await service.add_member(project_id=project_id, request=body)


@router.delete("/{project_id}/members/{user_id}", status_code=status.HTTP_200_OK)
async def remove_project_member(
    project_id: str,
    user_id: UUID,
    _member: ProjectMemberRecord = Depends(require_project_role(ProjectRole.OWNER)),
    service: ProjectServiceProtocol = Depends(get_project_service),
) -> dict[str, str]:
    return await service.remove_member(project_id=project_id, target_user_id=user_id)
