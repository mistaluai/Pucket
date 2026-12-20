from app.interfaces.services.prompt_label_service import PromptLabelServiceProtocol
from app.repositories.mock.prompt_mock_repository import MockPromptRepository
from app.schemas.labels import (
    AssignPromptLabelRequest,
    AssignPromptLabelResponse,
    DeletePromptLabelResponse,
)
from app.services.errors import ConflictError, NotFoundError


class PromptLabelService(PromptLabelServiceProtocol):
    """Service layer managing prompt labels via a shared mock repository."""

    def __init__(self, repository: MockPromptRepository) -> None:
        self._repository = repository

    def _require_prompt(self, project_id: str, prompt_name: str):
        """Ensure the prompt exists and is not archived."""
        prompt = self._repository.get_prompt(project_id, prompt_name)

        if prompt is None:
            raise NotFoundError(
                f"Prompt '{prompt_name}' not found in project '{project_id}'."
            )

        if prompt.archived:
            raise ConflictError(
                f"Cannot manage labels for archived prompt '{prompt_name}'."
            )

        return prompt

    async def assign_label(
        self,
        project_id: str,
        prompt_name: str,
        label_value: str,
        request: AssignPromptLabelRequest,
    ) -> AssignPromptLabelResponse:
        """Assign a label to a prompt version or update its version pointer."""

        self._require_prompt(project_id, prompt_name)

        # Verify that the requested version exists.
        version = self._repository.get_prompt_version(
            project_id=project_id,
            prompt_name=prompt_name,
            version_number=request.version_number,
        )

        if version is None:
            raise NotFoundError(
                f"Prompt version {request.version_number} not found "
                f"for prompt '{prompt_name}' in project '{project_id}'."
            )

        # Determine whether this label already exists.
        existing_labels = self._repository.get_labels_for_prompt(
            project_id=project_id,
            prompt_name=prompt_name,
        )

        label_exists = label_value in existing_labels

        # Create or update the label.
        self._repository.upsert_label(
            project_id=project_id,
            prompt_name=prompt_name,
            label_value=label_value,
            version_number=request.version_number,
        )

        return AssignPromptLabelResponse(
            status="updated" if label_exists else "assigned",
            project_id=project_id,
            prompt_name=prompt_name,
            label_value=label_value,
            version_number=request.version_number,
        )

    async def delete_label(
        self,
        project_id: str,
        prompt_name: str,
        label_value: str,
    ) -> DeletePromptLabelResponse:
        """Delete a label from a prompt."""

        self._require_prompt(project_id, prompt_name)

        deleted = self._repository.delete_label(
            project_id=project_id,
            prompt_name=prompt_name,
            label_value=label_value,
        )

        if not deleted:
            raise NotFoundError(
                f"Label '{label_value}' not found for prompt "
                f"'{prompt_name}' in project '{project_id}'."
            )

        return DeletePromptLabelResponse(
            status="deleted",
            project_id=project_id,
            prompt_name=prompt_name,
            label_value=label_value,
        )
