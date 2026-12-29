from typing import Any
import logging
from uuid import UUID

from app.interfaces.repositories.errors import DuplicateEntityError
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.interfaces.security.auth_security import ClockProtocol
from app.interfaces.services.prompt_version_service import PromptVersionServiceProtocol
from app.models.constants import ActorType
from app.models.prompt import PromptRecord, PromptVersionRecord
from app.schemas.common import PaginatedResponse, build_pagination
from app.schemas.prompt_version import (
    CreatePromptVersionRequest,
    PromptVersionResponse,
    PromptVersionSummary,
)
from app.security.clock import SystemClock
from app.services.errors import BadRequestError, ConflictError, NotFoundError
from app.services.validators import (
    validate_actor_type,
    validate_label,
    validate_non_blank_str,
    validate_pagination,
    validate_positive_int,
    validate_slug,
    validate_uuid,
)

logger = logging.getLogger(__name__)


class PromptVersionService(PromptVersionServiceProtocol):
    """Storage-agnostic prompt-version service coordinating operations via UnitOfWork."""

    def __init__(
        self,
        uow: UnitOfWorkProtocol,
        clock: ClockProtocol | None = None,
    ) -> None:
        self._uow = uow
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

    async def _require_prompt(
        self,
        project_id: UUID,
        prompt_name: str,
        *,
        for_update: bool = False,
    ) -> PromptRecord:
        prompt = await self._uow.prompts.get_prompt(
            project_id, prompt_name, for_update=for_update
        )
        if prompt is None:
            raise NotFoundError(
                f"Prompt '{prompt_name}' not found in project '{project_id}'."
            )
        return prompt

    async def _get_version_record(
        self,
        project_id: UUID,
        prompt_name: str,
        version_number: int,
    ) -> PromptVersionRecord:
        version = await self._uow.prompts.get_prompt_version(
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

        async with self._uow:
            prompt = await self._require_prompt(
                project_id, prompt_name, for_update=True
            )
            if prompt.archived:
                raise ConflictError(
                    f"Cannot add versions to archived prompt '{prompt_name}'.",
                    code="PROMPT_ARCHIVED",
                )

            try:
                new_version = await self._uow.prompts.create_prompt_version(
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

        logger.info(
            "Prompt version created: project_id=%s prompt_name=%s version=%s created_by=%s",
            project_id,
            prompt_name,
            new_version.version_number,
            created_by,
        )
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

        async with self._uow:
            await self._require_prompt(project_id, prompt_name)
            version = await self._get_version_record(
                project_id, prompt_name, version_number
            )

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

        async with self._uow:
            await self._require_prompt(project_id, prompt_name)
            versions, total_items = await self._uow.prompts.list_prompt_versions(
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

        async with self._uow:
            await self._require_prompt(project_id, prompt_name)

            version_number = await self._uow.prompts.get_label_version(
                project_id=project_id,
                prompt_name=prompt_name,
                label_value=label_value,
            )
            if version_number is None:
                raise NotFoundError(
                    f"Label '{label_value}' not found for prompt '{prompt_name}' "
                    f"in project '{project_id}'."
                )

            version = await self._get_version_record(
                project_id, prompt_name, version_number
            )

        return self._to_version_response(version)
