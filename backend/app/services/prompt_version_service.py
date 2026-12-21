from typing import Any
from uuid import UUID

from app.models.constants import ActorType
from app.interfaces.services.prompt_version_service import PromptVersionServiceProtocol
from app.repositories.mock.prompt_mock_repository import MockPromptRepository
from app.schemas.common import PaginatedResponse, build_pagination
from app.schemas.prompt_version import (
    CreatePromptVersionRequest,
    PromptVersionResponse,
    PromptVersionSummary,
)

from app.services.errors import BadRequestError, ConflictError, NotFoundError


from app.services.validators import (
    validate_actor_type,
    validate_non_blank_str,
    validate_pagination,
    validate_positive_int,
    validate_slug,
    validate_label,
    validate_uuid,
)

from app.interfaces.security.auth_security import ClockProtocol
from app.security.clock import SystemClock
from app.interfaces.repositories.errors import DuplicateEntityError
from app.models.prompt import PromptRecord, PromptVersionRecord


class PromptVersionService(PromptVersionServiceProtocol):
    """Production prompt-version service using the current repository."""

    def __init__(
        self,
        repository: MockPromptRepository,
        clock: ClockProtocol | None = None,
    ) -> None:
        self._repository = repository
        self._clock: ClockProtocol = clock or SystemClock()

    @staticmethod
    def _validate_create_request(
        request: CreatePromptVersionRequest,
    ) -> tuple[str, dict[str, Any], str | None]:
        template = validate_non_blank_str(
            request.template, "Prompt template", strip=False
        )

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

    def _require_prompt(self, project_id: UUID, prompt_name: str) -> PromptRecord:
        prompt = self._repository.get_prompt(project_id, prompt_name)
        if prompt is None:
            raise NotFoundError(
                f"Prompt '{prompt_name}' not found in project '{project_id}'."
            )
        return prompt

    def _get_version_record(
        self,
        project_id: UUID,
        prompt_name: str,
        version_number: int,
    ) -> PromptVersionRecord:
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
        return version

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
            created_by_type=version.created_by_type,
            created_at=version.created_at,
        )

    @staticmethod
    def _to_version_summary(version: PromptVersionRecord) -> PromptVersionSummary:
        return PromptVersionSummary(
            id=version.id,
            version_number=version.version_number,
            change_summary=version.change_summary,
            created_by=version.created_by,
            created_by_type=version.created_by_type,
            created_at=version.created_at,
        )

    async def create_version(
        self,
        project_id: UUID,
        prompt_name: str,
        request: CreatePromptVersionRequest,
        created_by: UUID,
        created_by_type: ActorType = "user",
    ) -> PromptVersionResponse:
        """Create a new immutable prompt version."""
        project_id = validate_uuid(project_id, "Project ID")
        prompt_name = validate_slug(prompt_name, "Prompt name")
        created_by = validate_uuid(created_by, "Created by")
        created_by_type = validate_actor_type(created_by_type)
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
                created_by_type=created_by_type,
                created_at=self._clock.now(),
            )
        except KeyError as exc:
            raise NotFoundError(
                f"Prompt '{prompt_name}' not found in project '{project_id}'."
            ) from exc
        except DuplicateEntityError as exc:
            raise ConflictError(
                f"Version conflict while creating a new version for prompt "
                f"'{prompt_name}' in project '{project_id}'. Please retry."
            ) from exc
        return self._to_version_response(new_version)

    async def get_version(
        self,
        project_id: UUID,
        prompt_name: str,
        version_number: int,
    ) -> PromptVersionResponse:
        """Retrieve a specific prompt version."""
        project_id = validate_uuid(project_id, "Project ID")
        prompt_name = validate_slug(prompt_name, "Prompt name")
        version_number = validate_positive_int(version_number, "Version number")
        self._require_prompt(project_id, prompt_name)

        version = self._get_version_record(project_id, prompt_name, version_number)
        return self._to_version_response(version)

    async def list_versions(
        self,
        project_id: UUID,
        prompt_name: str,
        page: int = 1,
        page_size: int = 20,
    ) -> PaginatedResponse[PromptVersionSummary]:
        """Retrieve paginated prompt version history."""
        project_id = validate_uuid(project_id, "Project ID")
        prompt_name = validate_slug(prompt_name, "Prompt name")
        validate_pagination(page, page_size)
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
        project_id: UUID,
        prompt_name: str,
        label_value: str,
    ) -> PromptVersionResponse:
        """Retrieve a prompt version through its associated label."""
        project_id = validate_uuid(project_id, "Project ID")
        prompt_name = validate_slug(prompt_name, "Prompt name")
        label_value = validate_label(label_value)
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

        version = self._get_version_record(project_id, prompt_name, version_number)
        return self._to_version_response(version)
