from interfaces.services.prompt_label_service import PromptLabelServiceProtocol
from repositories.mock.prompt_mock_repository import MockPromptRepository
from schemas.labels import (
    AssignPromptLabelRequest,
    AssignPromptLabelResponse,
    DeletePromptLabelResponse,
)
from services.errors import BadRequestError, ConflictError, NotFoundError
from services.validators import validate_label, validate_non_blank_str, validate_slug


class PromptLabelService(PromptLabelServiceProtocol):
    """Manage prompt labels.
    """

    def __init__(self, repository: MockPromptRepository) -> None:
        self._repository = repository

    @staticmethod
    def _validate_version_number(version_number: object) -> int:
        """Validate service-level calls that bypass Pydantic request parsing."""
        if (
            isinstance(version_number, bool)
            or not isinstance(version_number, int)
            or version_number < 1
        ):
            raise BadRequestError("Version number must be a positive integer.")
        return version_number

    def _require_active_prompt(self, project_id: str, prompt_name: str):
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

    @staticmethod
    def _validate_request(request: AssignPromptLabelRequest) -> int:
        if not isinstance(request, AssignPromptLabelRequest):
            raise BadRequestError("Request must be an AssignPromptLabelRequest.")
        return PromptLabelService._validate_version_number(request.version_number)

    async def assign_label(
        self,
        project_id: str,
        prompt_name: str,
        label_value: str,
        request: AssignPromptLabelRequest,
    ) -> AssignPromptLabelResponse:
        """Create a label or move an existing label to another version."""
        project_id = validate_non_blank_str(project_id, "Project ID")
        prompt_name = validate_slug(prompt_name, "Prompt name")
        label_value = validate_label(label_value)
        version_number = self._validate_request(request)

        self._require_active_prompt(project_id, prompt_name)

        version = self._repository.get_prompt_version(
            project_id=project_id,
            prompt_name=prompt_name,
            version_number=version_number,
        )
        if version is None:
            raise NotFoundError(
                f"Prompt version {version_number} not found for prompt "
                f"'{prompt_name}' in project '{project_id}'."
            )

        existing_labels = self._repository.get_labels_for_prompt(
            project_id=project_id,
            prompt_name=prompt_name,
        )
        label_exists = label_value in existing_labels

        try:
            self._repository.upsert_label(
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

        return AssignPromptLabelResponse(
            status="updated" if label_exists else "assigned",
            project_id=project_id,
            prompt_name=prompt_name,
            label_value=label_value,
            version_number=version_number,
        )

    async def delete_label(
        self,
        project_id: str,
        prompt_name: str,
        label_value: str,
    ) -> DeletePromptLabelResponse:
        """Remove a label from an active prompt."""
        project_id = validate_non_blank_str(project_id, "Project ID")
        prompt_name = validate_slug(prompt_name, "Prompt name")
        label_value = validate_label(label_value)

        self._require_active_prompt(project_id, prompt_name)

        try:
            deleted = self._repository.delete_label(
                project_id=project_id,
                prompt_name=prompt_name,
                label_value=label_value,
            )
        except KeyError as exc:
            raise NotFoundError(
                f"Prompt '{prompt_name}' not found in project '{project_id}'."
            ) from exc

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
