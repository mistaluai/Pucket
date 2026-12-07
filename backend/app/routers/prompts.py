from fastapi import APIRouter, Depends, Query, status
from interfaces.prompt_service import PromptServiceProtocol
from schemas.prompts import (
    ArchivePromptResponse,
    CreatePromptRequest,
    PromptListResponse,
    PromptResponse,
)
from services.mock.prompt_mock import PromptService

router = APIRouter(prefix="/projects/{project_id}/prompts", tags=["prompts"])


def get_prompt_service() -> PromptServiceProtocol:
    return PromptService()


@router.post("", status_code=status.HTTP_201_CREATED, response_model=PromptResponse)
async def create_prompt(
    project_id: str,
    body: CreatePromptRequest,
    service: PromptServiceProtocol = Depends(get_prompt_service),
) -> PromptResponse:
    return await service.create_prompt_with_v1(
        project_id=project_id,
        name=body.name,
        template=body.template,
        config=body.config,
        labels=body.labels,
    )


@router.get("", response_model=PromptListResponse)
async def list_prompts(
    project_id: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    include_archived: bool = Query(False),
    service: PromptServiceProtocol = Depends(get_prompt_service),
) -> PromptListResponse:
    return await service.list_prompts(
        project_id=project_id,
        page=page,
        page_size=page_size,
        include_archived=include_archived,
    )


@router.delete("/{prompt_name}", status_code=status.HTTP_200_OK, response_model=ArchivePromptResponse)
async def archive_prompt(
    project_id: str,
    prompt_name: str,
    service: PromptServiceProtocol = Depends(get_prompt_service),
) -> ArchivePromptResponse:
    return await service.archive_prompt(project_id=project_id, prompt_name=prompt_name)