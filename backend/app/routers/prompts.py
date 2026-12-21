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
from app.repositories.mock.project_mock_repository import ProjectMemberRecord
from app.schemas.projects import ProjectRole
from app.routers.params import SlugPath

router = APIRouter(prefix="/projects/{project_id}/prompts", tags=["prompts"])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=PromptResponse)
async def create_prompt(
    project_id: str,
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
        created_by=str(member.user_id),
    )


@router.get(
    "",
    response_model=PaginatedResponse[PromptSummaryResponse],
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def list_prompts(
    project_id: str,
    page: int = Query(1, ge=1),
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


@router.delete(
    "/{prompt_name}",
    status_code=status.HTTP_200_OK,
    response_model=ArchivePromptResponse,
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def archive_prompt(
    project_id: str,
    prompt_name: SlugPath,
    service: PromptServiceProtocol = Depends(get_prompt_service),
) -> ArchivePromptResponse:
    return await service.archive_prompt(project_id=project_id, prompt_name=prompt_name)
