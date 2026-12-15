import re
from datetime import datetime, timezone
from typing import Any, Dict, List

from interfaces.services.prompt_service import PromptServiceProtocol
from repositories.mock.prompt_mock_repository import MockPromptRepository
from schemas.common import PaginatedResponse, build_pagination
from schemas.prompts import (
    ArchivePromptResponse,
    PromptResponse,
    PromptSummaryResponse,
    PromptVersionSnapshot,
)
from services.errors import BadRequestError, ConflictError, NotFoundError

_SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class PromptService(PromptServiceProtocol):
    """Production prompt service using the current repository implementation.

    The repository is still the in-memory repository for now, but the service
    owns request validation, domain error translation, and response mapping so
    those rules do not depend on FastAPI callers.
    """

    def __init__(self, repository: MockPromptRepository) -> None:
        self._repository = repository

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def _validate_slug(value: str, field_name: str) -> str:
        if (
            not isinstance(value, str)
            or not value
            or not _SLUG_PATTERN.fullmatch(value)
        ):
            raise BadRequestError(
                f"{field_name} must be a lowercase slug using letters, numbers, and hyphens."
            )
        return value

    @classmethod
    def _validate_prompt_name(cls, name: str) -> str:
        return cls._validate_slug(name, "Prompt name")

    @classmethod
    def _validate_label_values(cls, labels: List[str] | None) -> List[str]:
        if labels is None:
            return []

        if not isinstance(labels, list):
            raise BadRequestError("Labels must be a list.")

        normalized: set[str] = set()
        for label in labels:
            normalized.add(cls._validate_slug(label, "Label"))
        return sorted(normalized)

    @staticmethod
    def _validate_page(page: int, page_size: int) -> None:
        if page < 1:
            raise BadRequestError("Page must be greater than or equal to 1.")
        if page_size < 1 or page_size > 100:
            raise BadRequestError("Page size must be between 1 and 100.")

    @staticmethod
    def _validate_template(template: str) -> str:
        if not isinstance(template, str) or not template.strip():
            raise BadRequestError("Prompt template cannot be blank.")
        return template

    @staticmethod
    def _validate_config(config: Dict[str, Any] | None) -> Dict[str, Any]:
        if config is None:
            return {}
        if not isinstance(config, dict):
            raise BadRequestError("Prompt config must be an object.")
        return config

    @staticmethod
    def _to_prompt_response(
        prompt: Any,
        version: Any,
        labels: Dict[str, int],
    ) -> PromptResponse:
        return PromptResponse(
            project_id=prompt.project_id,
            name=prompt.name,
            archived=prompt.archived,
            created_at=prompt.created_at,
            updated_at=version.created_at,
            labels=labels,
            versions=[
                PromptVersionSnapshot(
                    version=version.version_number,
                    template=version.template,
                    config=version.config,
                    created_at=version.created_at,
                )
            ],
        )

    @staticmethod
    def _to_prompt_summary(
        prompt: Any, labels: Dict[str, int]
    ) -> PromptSummaryResponse:
        return PromptSummaryResponse(
            project_id=prompt.project_id,
            name=prompt.name,
            archived=prompt.archived,
            latest_version=prompt.latest_version,
            labels=labels,
            created_at=prompt.created_at,
            updated_at=prompt.updated_at,
        )

    async def create_prompt_with_v1(
        self,
        project_id: str,
        name: str,
        template: str,
        created_by: str,
        config: Dict[str, Any] | None = None,
        labels: List[str] | None = None,
    ) -> PromptResponse:
        name = self._validate_prompt_name(name)
        template = self._validate_template(template)
        config = self._validate_config(config)
        label_values = self._validate_label_values(labels)

        if self._repository.get_prompt(project_id, name) is not None:
            raise ConflictError(
                f"Prompt '{name}' already exists in project '{project_id}'."
            )

        now = self._now()
        try:
            prompt = self._repository.create_prompt(
                project_id=project_id,
                name=name,
                created_at=now,
            )
        except ValueError as exc:
            raise ConflictError(
                f"Prompt '{name}' already exists in project '{project_id}'."
            ) from exc

        version = self._repository.create_prompt_version(
            project_id=project_id,
            prompt_name=name,
            template=template,
            config=config,
            change_summary="Initial prompt version",
            created_by=created_by,
            created_at=now,
        )

        for label in label_values:
            self._repository.upsert_label(
                project_id, name, label, version.version_number
            )

        return self._to_prompt_response(
            prompt,
            version,
            self._repository.get_labels_for_prompt(project_id, name),
        )

    async def list_prompts(
        self,
        project_id: str,
        page: int = 1,
        page_size: int = 10,
        include_archived: bool = False,
    ) -> PaginatedResponse[PromptSummaryResponse]:
        self._validate_page(page, page_size)

        prompts, total_items = self._repository.list_prompts(
            project_id=project_id,
            page=page,
            page_size=page_size,
            include_archived=include_archived,
        )

        items = [
            self._to_prompt_summary(
                prompt,
                self._repository.get_labels_for_prompt(
                    prompt.project_id,
                    prompt.name,
                ),
            )
            for prompt in prompts
        ]

        return PaginatedResponse(
            items=items,
            pagination=build_pagination(page, page_size, total_items),
        )

    async def archive_prompt(
        self,
        project_id: str,
        prompt_name: str,
    ) -> ArchivePromptResponse:
        prompt_name = self._validate_prompt_name(prompt_name)
        prompt = self._repository.get_prompt(project_id, prompt_name)
        if prompt is None:
            raise NotFoundError(
                f"Prompt '{prompt_name}' not found in project '{project_id}'."
            )

        if self._repository.has_active_labels(project_id, prompt_name):
            active_labels = list(
                self._repository.get_labels_for_prompt(project_id, prompt_name).keys()
            )
            raise ConflictError(
                f"Cannot archive prompt '{prompt_name}' because it has active labels: {active_labels}"
            )

        archived_prompt = self._repository.archive_prompt(
            project_id=project_id,
            prompt_name=prompt_name,
            archived_at=self._now(),
        )
        if archived_prompt is None:
            raise NotFoundError(
                f"Prompt '{prompt_name}' not found in project '{project_id}'."
            )
        if archived_prompt.archived_at is None:
            raise RuntimeError(
                f"Repository returned an archived prompt without archived_at: '{prompt_name}'."
            )

        return ArchivePromptResponse(
            status="archived",
            project_id=archived_prompt.project_id,
            prompt_name=archived_prompt.name,
            archived_at=archived_prompt.archived_at,
        )
