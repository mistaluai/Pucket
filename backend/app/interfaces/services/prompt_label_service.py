from typing import Protocol
from uuid import UUID

from app.schemas.labels import (
    AssignPromptLabelRequest,
    AssignPromptLabelResponse,
    DeletePromptLabelResponse,
)


class PromptLabelServiceProtocol(Protocol):
    """Protocol defining prompt label management operations."""

    async def assign_label(
        self,
        project_id: UUID,
        prompt_name: str,
        label_value: str,
        request: AssignPromptLabelRequest,
    ) -> AssignPromptLabelResponse:
        """
        Assign a label to a specific prompt version.

        Creates the label if it doesn't exist or updates
        its version pointer if it already exists.
        """
        ...

    async def delete_label(
        self,
        project_id: UUID,
        prompt_name: str,
        label_value: str,
    ) -> DeletePromptLabelResponse:
        """
        Delete a label from a prompt.
        """
        ...
