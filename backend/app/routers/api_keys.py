from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.dependencies import get_api_key_service, require_project_role
from app.interfaces.services.api_key_service import ApiKeyServiceProtocol
from app.models.project import ProjectMemberRecord
from app.schemas.api_keys import (
    ApiKeyResponse,
    CreateApiKeyRequest,
    CreateApiKeyResponse,
    RevokeApiKeyResponse,
)
from app.schemas.common import CursorPaginatedResponse
from app.schemas.projects import ProjectRole

router = APIRouter(
    prefix="/projects/{project_id}/api-keys",
    tags=["api keys"],
)


@router.post(
    "",
    response_model=CreateApiKeyResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a project API key",
    description=(
        "Creates a project-scoped API key for SDK authentication. "
        "The plaintext key is returned once in this response."
    ),
)
async def create_api_key(
    project_id: UUID,
    body: CreateApiKeyRequest,
    member: ProjectMemberRecord = Depends(require_project_role(ProjectRole.OWNER)),
    service: ApiKeyServiceProtocol = Depends(get_api_key_service),
) -> CreateApiKeyResponse:
    return await service.create_api_key(
        project_id=project_id,
        actor_id=member.user_id,
        request=body,
    )


@router.get(
    "",
    response_model=CursorPaginatedResponse[ApiKeyResponse],
    status_code=status.HTTP_200_OK,
    summary="List project API keys",
    description="Returns cursor-paginated API key metadata without plaintext secrets.",
    dependencies=[Depends(require_project_role(ProjectRole.OWNER))],
)
async def list_api_keys(
    project_id: UUID,
    include_revoked: bool = Query(default=False),
    cursor: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    service: ApiKeyServiceProtocol = Depends(get_api_key_service),
) -> CursorPaginatedResponse[ApiKeyResponse]:
    return await service.list_api_keys(
        project_id=project_id,
        include_revoked=include_revoked,
        cursor=cursor,
        limit=limit,
    )


@router.delete(
    "/{api_key_id}",
    response_model=RevokeApiKeyResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke a project API key",
    description="Idempotently revokes an API key while preserving historical run attribution.",
    dependencies=[Depends(require_project_role(ProjectRole.OWNER))],
)
async def revoke_api_key(
    project_id: UUID,
    api_key_id: UUID,
    service: ApiKeyServiceProtocol = Depends(get_api_key_service),
) -> RevokeApiKeyResponse:
    return await service.revoke_api_key(
        project_id=project_id,
        api_key_id=api_key_id,
    )
