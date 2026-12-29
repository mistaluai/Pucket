from typing import Any, Dict, List
import logging
from uuid import UUID

from app.interfaces.repositories.errors import DuplicateEntityError
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.interfaces.security.auth_security import ClockProtocol
from app.interfaces.services.prompt_service import PromptServiceProtocol
from app.models.constants import ActorType, MAX_PROMPT_LABELS
from app.models.prompt import PromptRecord, PromptVersionRecord
from app.schemas.common import PaginatedResponse, build_pagination
from app.schemas.prompts import (
    ArchivePromptResponse,
    PromptResponse,
    PromptSummaryResponse,
    PromptVersionSnapshot,
)
from app.security.clock import SystemClock
from app.services.errors import BadRequestError, ConflictError, NotFoundError
from app.services.validators import (
    validate_actor_type,
    validate_label,
    validate_non_blank_str,
    validate_pagination,
    validate_slug,
    validate_uuid,
)

logger = logging.getLogger(__name__)


class PromptService(PromptServiceProtocol):
    """Storage-agnostic prompt service coordinating operations via UnitOfWork."""

    def __init__(
        self,
        uow: UnitOfWorkProtocol,
        clock: ClockProtocol | None = None,
    ) -> None:
        self._uow = uow
        self._clock: ClockProtocol = clock or SystemClock()

    @staticmethod
    def _validate_label_values(labels: List[str] | None) -> List[str]:
        if labels is None:
            return []

        if not isinstance(labels, list):
            raise BadRequestError("Labels must be a list.")

        if len(labels) > MAX_PROMPT_LABELS:
            raise BadRequestError(
                f"At most {MAX_PROMPT_LABELS} labels may be assigned when creating a prompt."
            )

        normalized: set[str] = set()
        for label in labels:
            normalized.add(validate_label(label))
        return sorted(normalized)

    @staticmethod
    def _validate_config(config: Dict[str, Any] | None) -> Dict[str, Any]:
        if config is None:
            return {}
        if not isinstance(config, dict):
            raise BadRequestError("Prompt config must be an object.")
        return config

    @staticmethod
    def _to_prompt_response(
        prompt: PromptRecord,
        version: PromptVersionRecord,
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
        prompt: PromptRecord, labels: Dict[str, int]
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
        project_id: UUID,
        name: str,
        template: str,
        created_by: UUID,
        config: Dict[str, Any] | None = None,
        labels: List[str] | None = None,
        created_by_type: ActorType = "user",
    ) -> PromptResponse:
        project_id = validate_uuid(project_id, "Project ID")
        name = validate_slug(name, "Prompt name")
        template = validate_non_blank_str(template, "Prompt template", strip=False)
        created_by = validate_uuid(created_by, "Created by")
        created_by_type = validate_actor_type(created_by_type)
        config = self._validate_config(config)
        label_values = self._validate_label_values(labels)

        async with self._uow:
            if await self._uow.prompts.get_prompt(project_id, name) is not None:
                raise ConflictError(
                    f"Prompt '{name}' already exists in project '{project_id}'."
                )

            now = self._clock.now()
            try:
                prompt = await self._uow.prompts.create_prompt(
                    project_id=project_id,
                    name=name,
                    created_at=now,
                )
            except DuplicateEntityError as exc:
                raise ConflictError(
                    f"Prompt '{name}' already exists in project '{project_id}'."
                ) from exc

            version = await self._uow.prompts.create_prompt_version(
                project_id=project_id,
                prompt_name=name,
                template=template,
                config=config,
                change_summary="Initial prompt version",
                created_by=created_by,
                created_by_type=created_by_type,
                created_at=now,
            )
            for label in label_values:
                await self._uow.prompts.upsert_label(
                    project_id, name, label, version.version_number
                )

        assigned_labels = {label: version.version_number for label in label_values}

        logger.info(
            "Prompt created: project_id=%s prompt_name=%s version=%s created_by=%s labels=%d",
            project_id,
            name,
            version.version_number,
            created_by,
            len(label_values),
        )
        return self._to_prompt_response(
            prompt,
            version,
            assigned_labels,
        )

    async def get_prompt(
        self,
        project_id: UUID,
        prompt_name: str,
    ) -> PromptSummaryResponse:
        project_id = validate_uuid(project_id, "Project ID")
        prompt_name = validate_slug(prompt_name, "Prompt name")

        async with self._uow:
            prompt = await self._uow.prompts.get_prompt(project_id, prompt_name)
            if prompt is None:
                raise NotFoundError(
                    f"Prompt '{prompt_name}' not found in project '{project_id}'."
                )
            labels = await self._uow.prompts.get_labels_for_prompt(
                project_id, prompt_name
            )

        return self._to_prompt_summary(prompt, labels)

    async def list_prompts(
        self,
        project_id: UUID,
        page: int = 1,
        page_size: int = 10,
        include_archived: bool = False,
    ) -> PaginatedResponse[PromptSummaryResponse]:
        project_id = validate_uuid(project_id, "Project ID")
        validate_pagination(page, page_size)

        async with self._uow:
            prompts, total_items = await self._uow.prompts.list_prompts(
                project_id=project_id,
                page=page,
                page_size=page_size,
                include_archived=include_archived,
            )
            labels_by_prompt = (
                await self._uow.prompts.get_labels_for_prompts(
                    project_id=project_id,
                    prompt_ids=[prompt.id for prompt in prompts],
                )
                if prompts
                else {}
            )

        items = [
            self._to_prompt_summary(
                prompt,
                labels_by_prompt.get(prompt.id, {}),
            )
            for prompt in prompts
        ]

        return PaginatedResponse(
            items=items,
            pagination=build_pagination(page, page_size, total_items),
        )

    async def archive_prompt(
        self,
        project_id: UUID,
        prompt_name: str,
    ) -> ArchivePromptResponse:
        project_id = validate_uuid(project_id, "Project ID")
        prompt_name = validate_slug(prompt_name, "Prompt name")

        async with self._uow:
            prompt = await self._uow.prompts.get_prompt(
                project_id, prompt_name, for_update=True
            )
            if prompt is None:
                raise NotFoundError(
                    f"Prompt '{prompt_name}' not found in project '{project_id}'."
                )

            active_labels = list(
                (
                    await self._uow.prompts.get_labels_for_prompt(
                        project_id, prompt_name
                    )
                ).keys()
            )
            if active_labels:
                raise ConflictError(
                    f"Cannot archive prompt '{prompt_name}' because it has active labels: {active_labels}",
                    code="PROMPT_HAS_ACTIVE_LABELS",
                )
            if await self._uow.experiments.has_running_experiment(
                project_id, prompt.id
            ):
                raise ConflictError(
                    f"Cannot archive prompt '{prompt_name}' while it has a running experiment.",
                    code="PROMPT_HAS_RUNNING_EXPERIMENT",
                )

            archived_prompt = await self._uow.prompts.archive_prompt(
                project_id=project_id,
                prompt_name=prompt_name,
                archived_at=self._clock.now(),
            )
            if archived_prompt is None:
                raise NotFoundError(
                    f"Prompt '{prompt_name}' not found in project '{project_id}'."
                )
            if archived_prompt.archived_at is None:
                raise RuntimeError(
                    f"Repository returned an archived prompt without archived_at: '{prompt_name}'."
                )

        logger.info(
            "Prompt archived: project_id=%s prompt_name=%s",
            project_id,
            prompt_name,
        )
        return ArchivePromptResponse(
            status="archived",
            project_id=archived_prompt.project_id,
            prompt_name=archived_prompt.name,
            archived_at=archived_prompt.archived_at,
        )

    async def restore_prompt(
        self,
        project_id: UUID,
        prompt_name: str,
    ) -> PromptSummaryResponse:
        project_id = validate_uuid(project_id, "Project ID")
        prompt_name = validate_slug(prompt_name, "Prompt name")

        async with self._uow:
            prompt = await self._uow.prompts.get_prompt(
                project_id, prompt_name, for_update=True
            )
            if prompt is None:
                raise NotFoundError(
                    f"Prompt '{prompt_name}' not found in project '{project_id}'."
                )
            restored = await self._uow.prompts.restore_prompt(
                project_id=project_id,
                prompt_name=prompt_name,
                updated_at=self._clock.now(),
            )
            if restored is None:
                raise NotFoundError(
                    f"Prompt '{prompt_name}' not found in project '{project_id}'."
                )
            labels = await self._uow.prompts.get_labels_for_prompt(
                project_id, prompt_name
            )

        logger.info(
            "Prompt restored: project_id=%s prompt_name=%s",
            project_id,
            prompt_name,
        )
        return self._to_prompt_summary(restored, labels)
