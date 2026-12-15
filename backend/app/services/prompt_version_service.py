import re
from typing import Any

from interfaces.services.prompt_version_service import PromptVersionServiceProtocol
from repositories.mock.prompt_mock_repository import (
    MockPromptRepository,
    PromptVersionRecord,
)
from schemas.common import PaginatedResponse, build_pagination
from schemas.prompt_version import (
    CreatePromptVersionRequest,
    PromptVersionResponse,
    PromptVersionSummary,
)
from schemas.prompts import SLUG_PATTERN
from services.errors import BadRequestError, ConflictError, NotFoundError

_SLUG_RE = re.compile(SLUG_PATTERN)


class PromptVersionService(PromptVersionServiceProtocol):
    """Production prompt-version service using the current repository."""

    def __init__(self, repository: MockPromptRepository) -> None:
        self._repository = repository

    @staticmethod
    def _validate_slug(value: str, field_name: str) -> str:
        if not isinstance(value, str) or not value or not _SLUG_RE.fullmatch(value):
            raise BadRequestError(
                f"{field_name} must be a lowercase slug using letters, numbers, and hyphens."
            )
        return value

    @staticmethod
    def _validate_version_number(version_number: int) -> int:
        if isinstance(version_number, bool) or not isinstance(version_number, int):
            raise BadRequestError("Version number must be a positive integer.")
        if version_number < 1:
            raise BadRequestError("Version number must be a positive integer.")
        return version_number

    @staticmethod
    def _validate_pagination(page: int, page_size: int) -> None:
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            raise BadRequestError("Page must be greater than or equal to 1.")
        if (
            isinstance(page_size, bool)
            or not isinstance(page_size, int)
            or page_size < 1
            or page_size > 100
        ):
            raise BadRequestError("Page size must be between 1 and 100.")

    @staticmethod
    def _validate_create_request(
        request: CreatePromptVersionRequest,
    ) -> tuple[str, dict[str, Any], str | None]:
        template = request.template
        if not isinstance(template, str) or not template.strip():
            raise BadRequestError("Prompt template cannot be blank.")

        config = request.config
        if not isinstance(config, dict):
            raise BadRequestError("Prompt config must be an object.")

        change_summary = request.change_summary
        if change_summary is not None:
            if not isinstance(change_summary, str):
                raise BadRequestError("Change summary must be a string.")
            if len(change_summary) > 500:
                raise BadRequestError("Change summary must be at most 500 characters.")

        return template, config, change_summary

    def _require_prompt(self, project_id: str, prompt_name: str) -> Any:
        prompt_name = self._validate_slug(prompt_name, "Prompt name")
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

    @staticmethod
    def _to_version_summary(version: PromptVersionRecord) -> PromptVersionSummary:
        return PromptVersionSummary(
            id=version.id,
            version_number=version.version_number,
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
        prompt_name = self._validate_slug(prompt_name, "Prompt name")
        template, config, change_summary = self._validate_create_request(request)
        prompt = self._require_prompt(project_id, prompt_name)

        if prompt.archived:
            raise ConflictError(
                f"Cannot add versions to archived prompt '{prompt_name}'."
            )

        try:
            new_version = self._repository.create_prompt_version(
                project_id=project_id,
                prompt_name=prompt_name,
                template=template,
                config=config,
                change_summary=change_summary,
                created_by=created_by,
            )
        except KeyError as exc:
            raise NotFoundError(
                f"Prompt '{prompt_name}' not found in project '{project_id}'."
            ) from exc

        return self._to_version_response(new_version)

    async def get_version(
        self,
        project_id: str,
        prompt_name: str,
        version_number: int,
    ) -> PromptVersionResponse:
        """Retrieve a specific prompt version."""
        prompt_name = self._validate_slug(prompt_name, "Prompt name")
        version_number = self._validate_version_number(version_number)
        self._require_prompt(project_id, prompt_name)

        version = self._repository.get_prompt_version(
            project_id=project_id,
            prompt_name=prompt_name,
            version_number=version_number,
        )
        if version is None:
            raise NotFoundError(
                f"Prompt version {version_number} not found for prompt '{prompt_name}' "
                f"in project '{project_id}'."
            )

        return self._to_version_response(version)

    async def list_versions(
        self,
        project_id: str,
        prompt_name: str,
        page: int = 1,
        page_size: int = 20,
    ) -> PaginatedResponse[PromptVersionSummary]:
        """Retrieve paginated prompt version history."""
        prompt_name = self._validate_slug(prompt_name, "Prompt name")
        self._validate_pagination(page, page_size)
        self._require_prompt(project_id, prompt_name)

        versions, total_items = self._repository.list_prompt_versions(
            project_id=project_id,
            prompt_name=prompt_name,
            page=page,
            page_size=page_size,
        )

        return PaginatedResponse(
            items=[self._to_version_summary(version) for version in versions],
            pagination=build_pagination(page, page_size, total_items),
        )

    async def get_version_by_label(
        self,
        project_id: str,
        prompt_name: str,
        label_value: str,
    ) -> PromptVersionResponse:
        """Retrieve a prompt version through its associated label."""
        prompt_name = self._validate_slug(prompt_name, "Prompt name")
        label_value = self._validate_slug(label_value, "Label")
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
