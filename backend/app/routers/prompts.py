from uuid import UUID

from app.core.dependencies import (
    get_prompt_service,
    require_project_role,
)
from fastapi import APIRouter, Depends, Query, status
from app.interfaces.services.prompt_service import PromptServiceProtocol
from app.schemas.common import PaginatedResponse
from app.schemas.prompts import (
    ArchivePromptResponse,
    CreatePromptRequest,
    PromptResponse,
    PromptSummaryResponse,
)
from app.schemas.projects import ProjectRole
from app.routers.params import SlugPath
from app.models.constants import MAX_PAGE_NUMBER
from app.models.project import ProjectMemberRecord

router = APIRouter(prefix="/projects/{project_id}/prompts", tags=["prompts"])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=PromptResponse)
async def create_prompt(
    project_id: UUID,
    body: CreatePromptRequest,
    service: PromptServiceProtocol = Depends(get_prompt_service),
    member: ProjectMemberRecord = Depends(
        require_project_role(ProjectRole.COLLABORATOR)
    ),
) -> PromptResponse:
    return await service.create_prompt_with_v1(
        project_id=project_id,
        name=body.name,
        template=body.template,
        config=body.config,
        labels=body.labels,
        created_by=member.user_id,
        created_by_type="user",
    )


@router.get(
    "",
    response_model=PaginatedResponse[PromptSummaryResponse],
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def list_prompts(
    project_id: UUID,
    page: int = Query(1, ge=1, le=MAX_PAGE_NUMBER),
    page_size: int = Query(10, ge=1, le=100),
    include_archived: bool = Query(False),
    service: PromptServiceProtocol = Depends(get_prompt_service),
) -> PaginatedResponse[PromptSummaryResponse]:
    return await service.list_prompts(
        project_id=project_id,
        page=page,
        page_size=page_size,
        include_archived=include_archived,
    )


@router.get(
    "/{prompt_name}",
    status_code=status.HTTP_200_OK,
    response_model=PromptSummaryResponse,
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def get_prompt(
    project_id: UUID,
    prompt_name: SlugPath,
    service: PromptServiceProtocol = Depends(get_prompt_service),
) -> PromptSummaryResponse:
    return await service.get_prompt(project_id=project_id, prompt_name=prompt_name)


@router.delete(
    "/{prompt_name}",
    status_code=status.HTTP_200_OK,
    response_model=ArchivePromptResponse,
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def archive_prompt(
    project_id: UUID,
    prompt_name: SlugPath,
    service: PromptServiceProtocol = Depends(get_prompt_service),
) -> ArchivePromptResponse:
    return await service.archive_prompt(project_id=project_id, prompt_name=prompt_name)


@router.post(
    "/{prompt_name}/restore",
    status_code=status.HTTP_200_OK,
    response_model=PromptSummaryResponse,
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def restore_prompt(
    project_id: UUID,
    prompt_name: SlugPath,
    service: PromptServiceProtocol = Depends(get_prompt_service),
) -> PromptSummaryResponse:
    return await service.restore_prompt(project_id=project_id, prompt_name=prompt_name)
