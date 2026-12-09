from interfaces.services.prompt_version_service import PromptVersionServiceProtocol
from repositories.mock.prompt_mock_repository import (
    MockPromptRepository,
    PromptVersionRecord,
)
from schemas.prompt_version import (
    CreatePromptVersionRequest,
    PaginationResponse,
    PromptVersionListResponse,
    PromptVersionResponse,
    PromptVersionSummary,
)
from services.errors import NotFoundError, ConflictError


class PromptVersionService(PromptVersionServiceProtocol):
    """Service layer managing prompt versions via a shared mock repository."""

    def __init__(self, repository: MockPromptRepository) -> None:
        self._repository = repository

    def _require_prompt(self, project_id: str, prompt_name: str):
        prompt = self._repository.get_prompt(project_id, prompt_name)
        if prompt is None:
            raise NotFoundError(
                f"Prompt '{prompt_name}' not found in project '{project_id}'."
            )
        return prompt

    @staticmethod
    def _to_version_response(version: PromptVersionRecord) -> PromptVersionResponse:
        return PromptVersionResponse(
            id=version.id,
            prompt_name=version.prompt_name,
            version_number=version.version_number,
            template=version.template,
            config=version.config,
            change_summary=version.change_summary,
            created_by=version.created_by,
            created_at=version.created_at,
        )

    async def create_version(
        self,
        project_id: str,
        prompt_name: str,
        request: CreatePromptVersionRequest,
        created_by: str,
    ) -> PromptVersionResponse:
        """Create a new immutable prompt version."""
        prompt = self._require_prompt(project_id, prompt_name)
        if prompt.archived:
            raise ConflictError(
                f"Cannot add versions to archived prompt '{prompt_name}'."
            )

        new_version = self._repository.create_prompt_version(
            project_id=project_id,
            prompt_name=prompt_name,
            template=request.template,
            config=request.config,
            change_summary=request.change_summary,
            created_by=created_by,
        )
        return self._to_version_response(new_version)

    async def get_version(
        self,
        project_id: str,
        prompt_name: str,
        version_number: int,
    ) -> PromptVersionResponse:
        """Retrieve a specific prompt version."""
        self._require_prompt(project_id, prompt_name)

        version = self._repository.get_prompt_version(
            project_id=project_id,
            prompt_name=prompt_name,
            version_number=version_number,
        )
        if version is None:
            raise NotFoundError(
                f"Prompt version {version_number} not found for prompt '{prompt_name}' in project '{project_id}'."
            )

        return self._to_version_response(version)

    async def list_versions(
        self,
        project_id: str,
        prompt_name: str,
        page: int = 1,
        page_size: int = 20,
    ) -> PromptVersionListResponse:
        """Retrieve paginated prompt version history."""
        self._require_prompt(project_id, prompt_name)

        versions, total_items = self._repository.list_prompt_versions(
            project_id=project_id,
            prompt_name=prompt_name,
            page=page,
            page_size=page_size,
        )

        items = [
            PromptVersionSummary(
                id=version.id,
                version_number=version.version_number,
                change_summary=version.change_summary,
                created_by=version.created_by,
                created_at=version.created_at,
            )
            for version in versions
        ]

        total_pages = (
            (total_items + page_size - 1) // page_size if total_items > 0 else 0
        )

        return PromptVersionListResponse(
            items=items,
            pagination=PaginationResponse(
                page=page,
                page_size=page_size,
                total_items=total_items,
                total_pages=total_pages,
            ),
        )

    async def get_version_by_label(
        self,
        project_id: str,
        prompt_name: str,
        label_value: str,
    ) -> PromptVersionResponse:
        """Retrieve a prompt version through its associated label."""

        self._require_prompt(project_id, prompt_name)

        labels = self._repository.get_labels_for_prompt(
            project_id=project_id,
            prompt_name=prompt_name,
        )

        version_number = labels.get(label_value)

        if version_number is None:
            raise NotFoundError(
                f"Label '{label_value}' not found for prompt '{prompt_name}' "
                f"in project '{project_id}'."
            )

        return await self.get_version(
            project_id=project_id,
            prompt_name=prompt_name,
            version_number=version_number,
        )
