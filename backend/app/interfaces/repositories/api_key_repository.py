from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.models.api_key import ApiKeyRecord


class ApiKeyRepositoryProtocol(Protocol):
    """Storage-agnostic async repository contract for project API keys."""

    async def create_api_key(
        self,
        *,
        project_id: UUID,
        name: str,
        key_prefix: str,
        key_hash: str,
        created_by: UUID | None = None,
        api_key_id: UUID | None = None,
        created_at: datetime | None = None,
    ) -> ApiKeyRecord:
        """Create and persist a project API key record.

        Raises DuplicateEntityError on duplicate key_hash or active (project_id, name).
        """
        ...

    async def get_by_id(
        self, project_id: UUID, api_key_id: UUID
    ) -> ApiKeyRecord | None:
        """Retrieve an API key scoped to project_id (including revoked), or None."""
        ...

    async def get_by_key_hash(self, key_hash: str) -> ApiKeyRecord | None:
        """Retrieve an API key by its SHA-256 hash, or None if missing."""
        ...

    async def list_api_keys(
        self,
        project_id: UUID,
        *,
        include_revoked: bool = False,
        cursor: str | None = None,
        limit: int = 50,
    ) -> tuple[list[ApiKeyRecord], str | None]:
        """Return cursor-paginated API keys ordered by (created_at DESC, id DESC)."""
        ...

    async def revoke(
        self,
        project_id: UUID,
        api_key_id: UUID,
        *,
        revoked_at: datetime | None = None,
    ) -> ApiKeyRecord | None:
        """Idempotently revoke an API key in project_id, preserving original revoked_at.

        Returns None if api_key_id does not exist in project_id.
        """
        ...

    async def touch_last_used(
        self,
        api_key_id: UUID,
        *,
        used_at: datetime,
        min_interval_seconds: int = 300,
    ) -> bool:
        """Update last_used_at if the key is active and debounce interval elapsed.

        Returns True when updated, False when skipped or key is missing/revoked.
        """
        ...
