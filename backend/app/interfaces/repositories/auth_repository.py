from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.models.auth import SessionRecord, UserRecord
from collections.abc import Sequence


class UserRepositoryProtocol(Protocol):
    """Storage-agnostic async repository contract for user accounts."""

    async def get_by_email(self, email: str) -> UserRecord | None:
        """Retrieve a user by normalized email (strip + casefold), or None."""
        ...

    async def get_by_id(self, user_id: UUID) -> UserRecord | None:
        """Retrieve a user by UUID, or None if missing."""
        ...

    async def create_user(
        self,
        email: str,
        password_hash: str,
        full_name: str | None = None,
        created_at: datetime | None = None,
    ) -> UserRecord:
        """Create a user with a normalized (strip + casefold) email.

        Raises DuplicateEntityError if the normalized email already exists.
        """
        ...

    async def get_by_ids(self, user_ids: Sequence[UUID]) -> dict[UUID, UserRecord]:
        """Batch-fetch users by UUIDs, returning {user_id: UserRecord}."""
        ...


class SessionRepositoryProtocol(Protocol):
    """Storage-agnostic async repository contract for access-token sessions."""

    async def create_session(
        self,
        user_id: UUID,
        token_hash: str,
        expires_at: datetime,
        created_at: datetime | None = None,
    ) -> SessionRecord:
        """Create and persist a session for an existing user_id.

        Raises DuplicateEntityError if token_hash already exists.
        """
        ...

    async def get_by_token_hash(self, token_hash: str) -> SessionRecord | None:
        """Retrieve a session by its SHA-256 token hash, or None if missing."""
        ...

    async def revoke(
        self,
        session_id: UUID,
        revoked_at: datetime | None = None,
    ) -> None:
        """Idempotently revoke a session, preserving any existing revoked_at.

        Safe no-op if session_id does not exist or is already revoked.
        """
        ...


class AuthRepositoryProtocol(
    UserRepositoryProtocol, SessionRepositoryProtocol, Protocol
):
    """Combined storage-agnostic async repository contract for users and sessions."""
