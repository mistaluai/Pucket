from typing import Any, Dict, List, Protocol
from uuid import UUID

from app.models.constants import ActorType
from app.schemas.common import PaginatedResponse
from app.schemas.prompts import (
    ArchivePromptResponse,
    PromptResponse,
    PromptSummaryResponse,
)


class PromptServiceProtocol(Protocol):
    async def create_prompt_with_v1(
        self,
        project_id: UUID,
        name: str,
        template: str,
        created_by: UUID,
        config: Dict[str, Any] | None = None,
        labels: List[str] | None = None,
        created_by_type: ActorType = "user",
    ) -> PromptResponse: ...

    async def get_prompt(
        self,
        project_id: UUID,
        prompt_name: str,
    ) -> PromptSummaryResponse: ...

    async def list_prompts(
        self,
        project_id: UUID,
        page: int = 1,
        page_size: int = 10,
        include_archived: bool = False,
    ) -> PaginatedResponse[PromptSummaryResponse]: ...

    async def archive_prompt(
        self,
        project_id: UUID,
        prompt_name: str,
    ) -> ArchivePromptResponse: ...

    async def restore_prompt(
        self,
        project_id: UUID,
        prompt_name: str,
    ) -> PromptSummaryResponse: ...
