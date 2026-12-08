from datetime import datetime, timezone
from typing import Any, Dict, List

from interfaces.services.prompt_service import PromptServiceProtocol
from repositories.mock.prompt_mock_repository import MockPromptRepository
from schemas.prompts import (
    ArchivePromptResponse,
    PromptListResponse,
    PromptResponse,
    PromptSummaryResponse,
    PromptVersionResponse,
)
from services.errors import ConflictError, NotFoundError


class PromptService(PromptServiceProtocol):
    """Service layer managing prompts using a shared in-memory mock repository."""

    def __init__(self, repository: MockPromptRepository) -> None:
        self._repository = repository

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    async def create_prompt_with_v1(
        self,
        project_id: str,
        name: str,
        template: str,
        config: Dict[str, Any] | None = None,
        labels: List[str] | None = None,
    ) -> PromptResponse:
        if self._repository.get_prompt(project_id, name) is not None:
            raise ConflictError(f"Prompt '{name}' already exists in project '{project_id}'.")

        now = self._now()
        prompt = self._repository.create_prompt(
            project_id=project_id,
            name=name,
            created_at=now,
        )
        v1 = self._repository.create_prompt_version(
            project_id=project_id,
            prompt_name=name,
            template=template,
            config=config or {},
            change_summary="Initial prompt version",
            created_by="user-123",
            created_at=now,
        )

        for label in sorted(set(labels or [])):
            self._repository.upsert_label(project_id, name, label, v1.version_number)

        return PromptResponse(
            project_id=prompt.project_id,
            name=prompt.name,
            archived=prompt.archived,
            created_at=prompt.created_at,
            updated_at=v1.created_at,
            labels=self._repository.get_labels_for_prompt(project_id, name),
            versions=[
                PromptVersionResponse(
                    version=v1.version_number,
                    template=v1.template,
                    config=v1.config,
                    created_at=v1.created_at,
                )
            ],
        )

    async def list_prompts(
        self,
        project_id: str,
        page: int = 1,
        page_size: int = 10,
        include_archived: bool = False,
    ) -> PromptListResponse:
        prompts, total = self._repository.list_prompts(
            project_id=project_id,
            page=page,
            page_size=page_size,
            include_archived=include_archived,
        )

        items = [
            PromptSummaryResponse(
                project_id=prompt.project_id,
                name=prompt.name,
                archived=prompt.archived,
                latest_version=prompt.latest_version,
                labels=self._repository.get_labels_for_prompt(prompt.project_id, prompt.name),
                created_at=prompt.created_at,
                updated_at=prompt.updated_at,
            )
            for prompt in prompts
        ]
        total_pages = (total + page_size - 1) // page_size if total > 0 else 1

        return PromptListResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    async def archive_prompt(self, project_id: str, prompt_name: str) -> ArchivePromptResponse:
        prompt = self._repository.get_prompt(project_id, prompt_name)
        if prompt is None:
            raise NotFoundError(f"Prompt '{prompt_name}' not found in project '{project_id}'.")

        if self._repository.has_active_labels(project_id, prompt_name):
            active_labels = list(self._repository.get_labels_for_prompt(project_id, prompt_name).keys())
            raise ConflictError(
                f"Cannot archive prompt '{prompt_name}' because it has active labels: {active_labels}"
            )

        archived_prompt = self._repository.archive_prompt(
            project_id=project_id,
            prompt_name=prompt_name,
            archived_at=self._now(),
        )
        assert archived_prompt is not None and archived_prompt.archived_at is not None

        return ArchivePromptResponse(
            status="archived",
            project_id=archived_prompt.project_id,
            prompt_name=archived_prompt.name,
            archived_at=archived_prompt.archived_at,
        )

        assert archived_prompt is not None and archived_prompt.archived_at is not None

        return ArchivePromptResponse(
            status="archived",
            project_id=archived_prompt.project_id,
            prompt_name=archived_prompt.name,
            archived_at=archived_prompt.archived_at,
        )