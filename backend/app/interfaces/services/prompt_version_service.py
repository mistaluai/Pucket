from typing import Protocol

from schemas.prompt_version import (
    CreatePromptVersionRequest,
    PromptVersionListResponse,
    PromptVersionResponse,
)


class PromptVersionServiceProtocol(Protocol):

    async def create_version(
        self,
        project_id: str,
        prompt_name: str,
        request: CreatePromptVersionRequest,
        created_by: str,
    ) -> PromptVersionResponse:
        """
        Create a new immutable version of an existing prompt.

        The version number is automatically incremented.
        """

    async def list_versions(
        self,
        project_id: str,
        prompt_name: str,
        page: int = 1,
        page_size: int = 20,
    ) -> PromptVersionListResponse:
        """
        Retrieve paginated version history for a prompt.
        """

    async def get_version(
        self,
        project_id: str,
        prompt_name: str,
        version_number: int,
    ) -> PromptVersionResponse:
        """
        Retrieve a specific immutable version of a prompt.
        """

    async def get_version_by_label(
        self,
        project_id: str,
        prompt_name: str,
        label_value: str,
    ) -> PromptVersionResponse:
        """
        Retrieve a specific immutable version of a prompt by its label.
        """
