from typing import Protocol
from uuid import UUID

from app.models.api_key import ApiKeyRecord
from app.schemas.api_keys import (
    ApiKeyResponse,
    CreateApiKeyRequest,
    CreateApiKeyResponse,
    RevokeApiKeyResponse,
)
from app.schemas.common import CursorPaginatedResponse


class ApiKeyServiceProtocol(Protocol):
    """Protocol defining project API key management and authentication."""

    async def create_api_key(
        self,
        project_id: UUID,
        actor_id: UUID,
        request: CreateApiKeyRequest,
    ) -> CreateApiKeyResponse: ...

    async def list_api_keys(
        self,
        project_id: UUID,
        *,
        include_revoked: bool = False,
        cursor: str | None = None,
        limit: int = 50,
    ) -> CursorPaginatedResponse[ApiKeyResponse]: ...

    async def revoke_api_key(
        self,
        project_id: UUID,
        api_key_id: UUID,
    ) -> RevokeApiKeyResponse: ...

    async def resolve_api_key(
        self,
        raw_key: str,
        *,
        expected_project_id: UUID | None = None,
        touch_last_used: bool = True,
    ) -> ApiKeyRecord: ...
