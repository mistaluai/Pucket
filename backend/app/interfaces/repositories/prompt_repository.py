from collections.abc import Sequence
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from app.models.constants import ActorType
from app.models.prompt import PromptRecord, PromptVersionRecord


class PromptRepositoryProtocol(Protocol):
    """Storage-agnostic async repository contract for prompts, versions, and labels."""

    async def create_prompt(
        self,
        project_id: UUID,
        name: str,
        created_at: datetime | None = None,
        archived: bool = False,
        archived_at: datetime | None = None,
    ) -> PromptRecord:
        """Create a prompt scoped to project_id.

        Raises DuplicateEntityError if (project_id, name) already exists.
        """
        ...

    async def get_prompt(
        self,
        project_id: UUID,
        prompt_name: str,
        *,
        for_update: bool = False,
    ) -> PromptRecord | None: ...

    async def list_prompts(
        self,
        project_id: UUID,
        page: int = 1,
        page_size: int = 10,
        include_archived: bool = False,
    ) -> tuple[list[PromptRecord], int]:
        """Return paginated prompts ordered by (created_at DESC, name ASC)."""
        ...

    async def archive_prompt(
        self,
        project_id: UUID,
        prompt_name: str,
        archived_at: datetime | None = None,
    ) -> PromptRecord | None:
        """Idempotently archive a prompt, preserving existing archived_at/updated_at.

        Returns None if the prompt does not exist in project_id.
        """
        ...

    async def restore_prompt(
        self,
        project_id: UUID,
        prompt_name: str,
        updated_at: datetime | None = None,
    ) -> PromptRecord | None:
        """Idempotently restore an archived prompt, clearing archived/archived_at.

        Preserves updated_at if already active. Returns None if missing.
        """
        ...

    async def create_prompt_version(
        self,
        project_id: UUID,
        prompt_name: str,
        template: str,
        config: dict[str, Any] | None = None,
        change_summary: str | None = None,
        created_by: UUID | None = None,
        created_by_type: ActorType | None = None,
        created_at: datetime | None = None,
        version_id: UUID | None = None,
    ) -> PromptVersionRecord:
        """Append a new immutable version.

        Raises KeyError if the parent prompt is missing, or DuplicateEntityError
        on a concurrent version-number conflict.
        """
        ...

    async def get_prompt_version(
        self,
        project_id: UUID,
        prompt_name: str,
        version_number: int,
    ) -> PromptVersionRecord | None: ...

    async def get_prompt_version_by_id(
        self,
        project_id: UUID,
        version_id: UUID,
    ) -> PromptVersionRecord | None: ...

    async def get_latest_prompt_version(
        self,
        project_id: UUID,
        prompt_name: str,
    ) -> PromptVersionRecord | None: ...

    async def list_prompt_versions(
        self,
        project_id: UUID,
        prompt_name: str,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[PromptVersionRecord], int]:
        """Return paginated versions ordered by version_number DESC."""
        ...

    async def upsert_label(
        self,
        project_id: UUID,
        prompt_name: str,
        label_value: str,
        version_number: int,
    ) -> bool:
        """Create or update a label pointer. Returns True if created, False if updated.

        Raises KeyError if the parent prompt does not exist.
        """
        ...

    async def get_label_version(
        self,
        project_id: UUID,
        prompt_name: str,
        label_value: str,
    ) -> int | None: ...

    async def get_labels_for_prompt(
        self, project_id: UUID, prompt_name: str
    ) -> dict[str, int]: ...

    async def get_labels_for_prompts(
        self,
        project_id: UUID,
        prompt_ids: Sequence[UUID],
    ) -> dict[UUID, dict[str, int]]:
        """Return {prompt_id: {label_value: version_number}} for prompts in project_id.

        Returns {} for empty prompt_ids. Prompts with no labels or outside project_id
        are omitted; callers should use .get(prompt_id, {}).
        """
        ...

    async def delete_label(
        self,
        project_id: UUID,
        prompt_name: str,
        label_value: str,
    ) -> bool:
        """Delete a label pointer.

        Returns True if the label existed and was deleted, or False if either
        the prompt or the label does not exist in project_id.
        """
        ...
