from typing import Protocol
from uuid import UUID

from app.schemas.prompt_comparison import PromptComparisonResponse


class PromptComparisonServiceProtocol(Protocol):
    """Protocol defining prompt version comparison operations."""

    async def compare_versions(
        self,
        project_id: UUID,
        prompt_name: str,
        base_ref: str,
        target_ref: str,
    ) -> PromptComparisonResponse:
        """Compare two versions of a prompt by version number, label, or 'latest'."""
        ...
