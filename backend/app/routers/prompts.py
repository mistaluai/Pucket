from fastapi import APIRouter, Depends, HTTPException, Query, status
from schemas.prompts import CreatePromptRequest
from services.mock.prompt_mock import (
    ConflictError,
    NotFoundError,
    PromptService,
    ValidationDomainError,
)

router = APIRouter(prefix="/projects/{project_id}/prompts", tags=["prompts"])


def get_prompt_service() -> PromptService:
    return PromptService()


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_prompt(
    project_id: str,
    body: CreatePromptRequest,
    service: PromptService = Depends(get_prompt_service),
):
    try:
        return await service.create_prompt_with_v1(
            project_id=project_id,
            name=body.name,
            template=body.template,
            config=body.config,
            labels=body.labels,
        )
    except ValidationDomainError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    except ConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))


@router.get("")
async def list_prompts(
    project_id: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    include_archived: bool = Query(False),
    service: PromptService = Depends(get_prompt_service),
):
    return await service.list_prompts(
        project_id=project_id,
        page=page,
        page_size=page_size,
        include_archived=include_archived,
    )


@router.delete("/{prompt_name}", status_code=status.HTTP_200_OK)
async def archive_prompt(
    project_id: str,
    prompt_name: str,
    service: PromptService = Depends(get_prompt_service),
):
    try:
        return await service.archive_prompt(project_id=project_id, prompt_name=prompt_name)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))