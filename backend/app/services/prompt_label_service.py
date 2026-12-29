from uuid import UUID
import logging

from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.interfaces.services.prompt_label_service import PromptLabelServiceProtocol
from app.models.prompt import PromptRecord
from app.schemas.labels import (
    AssignPromptLabelRequest,
    AssignPromptLabelResponse,
    DeletePromptLabelResponse,
)
from app.services.errors import BadRequestError, ConflictError, NotFoundError
from app.services.validators import (
    validate_label,
    validate_positive_int,
    validate_slug,
    validate_uuid,
)

logger = logging.getLogger(__name__)


class PromptLabelService(PromptLabelServiceProtocol):
    """Storage-agnostic prompt-label service coordinating operations via UnitOfWork."""

    def __init__(self, uow: UnitOfWorkProtocol) -> None:
        self._uow = uow

    async def _require_active_prompt(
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

        if prompt.archived:
            raise ConflictError(
                f"Cannot manage labels for archived prompt '{prompt_name}'.",
                code="PROMPT_ARCHIVED",
            )

        return prompt

    @staticmethod
    def _validate_request(request: AssignPromptLabelRequest) -> int:
        if not isinstance(request, AssignPromptLabelRequest):
            raise BadRequestError("Request must be an AssignPromptLabelRequest.")
        return validate_positive_int(request.version_number, "Version number")

    async def assign_label(
        self,
        project_id: UUID,
        prompt_name: str,
        label_value: str,
        request: AssignPromptLabelRequest,
    ) -> AssignPromptLabelResponse:
        """Create a label or move an existing label to another version."""
        project_id = validate_uuid(project_id, "Project ID")
        prompt_name = validate_slug(prompt_name, "Prompt name")
        label_value = validate_label(label_value)
        version_number = self._validate_request(request)

        async with self._uow:
            await self._require_active_prompt(project_id, prompt_name, for_update=True)

            version = await self._uow.prompts.get_prompt_version(
                project_id=project_id,
                prompt_name=prompt_name,
                version_number=version_number,
            )
            if version is None:
                raise NotFoundError(
                    f"Prompt version {version_number} not found for prompt "
                    f"'{prompt_name}' in project '{project_id}'."
                )

            try:
                created = await self._uow.prompts.upsert_label(
                    project_id=project_id,
                    prompt_name=prompt_name,
                    label_value=label_value,
                    version_number=version_number,
                )
            except KeyError as exc:
                # The prompt may have disappeared between validation and write.
                raise NotFoundError(
                    f"Prompt '{prompt_name}' not found in project '{project_id}'."
                ) from exc

        logger.info(
            "Prompt label %s: project_id=%s prompt_name=%s label=%s version=%s",
            "assigned" if created else "updated",
            project_id,
            prompt_name,
            label_value,
            version_number,
        )
        return AssignPromptLabelResponse(
            status="assigned" if created else "updated",
            project_id=project_id,
            prompt_name=prompt_name,
            label_value=label_value,
            version_number=version_number,
        )

    async def delete_label(
        self,
        project_id: UUID,
        prompt_name: str,
        label_value: str,
    ) -> DeletePromptLabelResponse:
        """Remove a label from an active prompt."""
        project_id = validate_uuid(project_id, "Project ID")
        prompt_name = validate_slug(prompt_name, "Prompt name")
        label_value = validate_label(label_value)

        async with self._uow:
            prompt = await self._require_active_prompt(
                project_id, prompt_name, for_update=True
            )
            if await self._uow.experiments.has_active_experiment_with_fallback_label(
                project_id, prompt.id, label_value
            ):
                raise ConflictError(
                    f"Cannot delete label '{label_value}' while it is used as a fallback by an active experiment.",
                    code="LABEL_IN_USE",
                )

            deleted = await self._uow.prompts.delete_label(
                project_id=project_id,
                prompt_name=prompt_name,
                label_value=label_value,
            )
            if not deleted:
                raise NotFoundError(
                    f"Label '{label_value}' not found for prompt "
                    f"'{prompt_name}' in project '{project_id}'."
                )

        logger.info(
            "Prompt label deleted: project_id=%s prompt_name=%s label=%s",
            project_id,
            prompt_name,
            label_value,
        )
        return DeletePromptLabelResponse(
            status="deleted",
            project_id=project_id,
            prompt_name=prompt_name,
            label_value=label_value,
        )
