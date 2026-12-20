from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.schemas.auth import SessionRecord, UserRecord


class UserRepositoryProtocol(Protocol):
    def get_by_email(self, email: str) -> UserRecord | None: ...

    def get_by_id(self, user_id: UUID) -> UserRecord | None: ...

    def create_user(
        self, email: str, password_hash: str, full_name: str | None
    ) -> UserRecord: ...


class SessionRepositoryProtocol(Protocol):
    def create_session(
        self, user_id: UUID, token_hash: str, expires_at: datetime
    ) -> SessionRecord: ...

    def get_by_token_hash(self, token_hash: str) -> SessionRecord | None: ...

    def revoke(self, session_id: UUID) -> None: ...
