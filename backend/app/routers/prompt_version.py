from core.dependencies import (
    get_prompt_comparison_service,
    get_prompt_version_service,
    require_project_role,
)
from fastapi import APIRouter, Depends, Path, Query, status

from interfaces.services.prompt_version_service import (
    PromptVersionServiceProtocol,
)
from interfaces.services.prompt_comparison_service import (
    PromptComparisonServiceProtocol,
)

from schemas.common import PaginatedResponse
from schemas.prompt_version import (
    CreatePromptVersionRequest,
    PromptVersionResponse,
    PromptVersionSummary,
)
from repositories.mock.project_mock_repository import ProjectMemberRecord
from schemas.projects import ProjectRole
from schemas.prompts import LabelPath, SlugPath
from schemas.prompt_comparison import PromptComparisonResponse

router = APIRouter(
    prefix="/projects/{project_id}/prompts/{prompt_name}/versions",
    tags=["prompt versions"],
)


@router.post(
    "",
    response_model=PromptVersionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new prompt version",
    description="Creates a new immutable version of an existing prompt.",
)
async def create_prompt_version(
    project_id: str,
    prompt_name: SlugPath,
    request: CreatePromptVersionRequest,
    service: PromptVersionServiceProtocol = Depends(get_prompt_version_service),
    member: ProjectMemberRecord = Depends(
        require_project_role(ProjectRole.COLLABORATOR)
    ),
) -> PromptVersionResponse:

    return await service.create_version(
        project_id=project_id,
        prompt_name=prompt_name,
        request=request,
        created_by=str(member.user_id),
    )


@router.get(
    "",
    response_model=PaginatedResponse[PromptVersionSummary],
    status_code=status.HTTP_200_OK,
    summary="List prompt versions",
    description="Returns paginated version history for a prompt.",
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def list_prompt_versions(
    project_id: str,
    prompt_name: SlugPath,
    page: int = Query(
        default=1,
        ge=1,
        description="Page number",
    ),
    page_size: int = Query(
        default=20,
        ge=1,
        le=100,
        description="Number of versions per page",
    ),
    service: PromptVersionServiceProtocol = Depends(get_prompt_version_service),
) -> PaginatedResponse[PromptVersionSummary]:

    return await service.list_versions(
        project_id=project_id,
        prompt_name=prompt_name,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/labels/{label_value}",
    response_model=PromptVersionResponse,
    status_code=status.HTTP_200_OK,
    summary="Get prompt version by label",
    description="Resolves a label and retrieves its associated prompt version.",
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def get_prompt_version_by_label(
    project_id: str,
    prompt_name: SlugPath,
    label_value: LabelPath,
    service: PromptVersionServiceProtocol = Depends(get_prompt_version_service),
) -> PromptVersionResponse:

    return await service.get_version_by_label(
        project_id=project_id,
        prompt_name=prompt_name,
        label_value=label_value,
    )


@router.get(
    "/compare",
    response_model=PromptComparisonResponse,
    status_code=status.HTTP_200_OK,
    summary="Compare two prompt versions",
    description=(
        "Compares template text and configuration between two prompt versions "
        "resolved by version number, label, or 'latest'."
    ),
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def compare_prompt_versions(
    project_id: str,
    prompt_name: SlugPath,
    base: str = Query(
        ...,
        min_length=1,
        description="Base reference: version number, label, or 'latest'",
    ),
    target: str = Query(
        ...,
        min_length=1,
        description="Target reference: version number, label, or 'latest'",
    ),
    service: PromptComparisonServiceProtocol = Depends(get_prompt_comparison_service),
) -> PromptComparisonResponse:
    return await service.compare_versions(
        project_id=project_id,
        prompt_name=prompt_name,
        base_ref=base,
        target_ref=target,
    )


@router.get(
    "/{version_number}",
    response_model=PromptVersionResponse,
    status_code=status.HTTP_200_OK,
    summary="Get a specific prompt version",
    description="Retrieves a specific immutable version of a prompt.",
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def get_prompt_version(
    project_id: str,
    prompt_name: SlugPath,
    version_number: int = Path(
        ...,
        ge=1,
        description="Prompt version number",
    ),
    service: PromptVersionServiceProtocol = Depends(get_prompt_version_service),
) -> PromptVersionResponse:

    return await service.get_version(
        project_id=project_id,
        prompt_name=prompt_name,
        version_number=version_number,
    )
