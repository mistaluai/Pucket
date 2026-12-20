from typing import Any, Dict, List, Protocol

from app.schemas.common import PaginatedResponse
from app.schemas.prompts import (
    ArchivePromptResponse,
    PromptResponse,
    PromptSummaryResponse,
)


class PromptServiceProtocol(Protocol):
    async def create_prompt_with_v1(
        self,
        project_id: str,
        name: str,
        template: str,
        created_by: str,
        config: Dict[str, Any] | None = None,
        labels: List[str] | None = None,
    ) -> PromptResponse: ...

    async def list_prompts(
        self,
        project_id: str,
        page: int = 1,
        page_size: int = 10,
        include_archived: bool = False,
    ) -> PaginatedResponse[PromptSummaryResponse]: ...

    async def archive_prompt(
        self,
        project_id: str,
        prompt_name: str,
    ) -> ArchivePromptResponse: ...
