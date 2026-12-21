from uuid import UUID

from app.core.dependencies import get_prompt_label_service, require_project_role
from fastapi import APIRouter, Depends, status
from app.interfaces.services.prompt_label_service import PromptLabelServiceProtocol
from app.schemas.labels import (
    AssignPromptLabelRequest,
    AssignPromptLabelResponse,
    DeletePromptLabelResponse,
)
from app.schemas.projects import ProjectRole
from app.routers.params import LabelPath, SlugPath

router = APIRouter(
    prefix="/projects/{project_id}/prompts/{prompt_name}/labels",
    tags=["prompt labels"],
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)


@router.put(
    "/{label_value}",
    response_model=AssignPromptLabelResponse,
    status_code=status.HTTP_200_OK,
    summary="Create or update a prompt label",
    description="Assigns a label to a prompt version or updates its existing version pointer.",
)
async def assign_prompt_label(
    project_id: UUID,
    prompt_name: SlugPath,
    label_value: LabelPath,
    request: AssignPromptLabelRequest,
    service: PromptLabelServiceProtocol = Depends(get_prompt_label_service),
) -> AssignPromptLabelResponse:
    return await service.assign_label(
        project_id=project_id,
        prompt_name=prompt_name,
        label_value=label_value,
        request=request,
    )


@router.delete(
    "/{label_value}",
    response_model=DeletePromptLabelResponse,
    status_code=status.HTTP_200_OK,
    summary="Delete a prompt label",
    description="Removes a label pointer from a prompt.",
)
async def delete_prompt_label(
    project_id: UUID,
    prompt_name: SlugPath,
    label_value: LabelPath,
    service: PromptLabelServiceProtocol = Depends(get_prompt_label_service),
) -> DeletePromptLabelResponse:
    return await service.delete_label(
        project_id=project_id,
        prompt_name=prompt_name,
        label_value=label_value,
    )
