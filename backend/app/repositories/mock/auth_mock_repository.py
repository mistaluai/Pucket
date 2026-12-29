import copy
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from pwdlib import PasswordHash

from app.interfaces.repositories.errors import DuplicateEntityError
from app.models.auth import SessionRecord, UserRecord
from collections.abc import Sequence

SEED_OWNER_ID = UUID("11111111-1111-1111-1111-111111111111")
SEED_COLLAB_ID = UUID("22222222-2222-2222-2222-222222222222")

_password_hasher = PasswordHash.recommended()
_DEFAULT_SEED_PASSWORD_HASH = _password_hasher.hash("password123")


class DuplicateUserError(DuplicateEntityError):
    """Raised when a repository cannot create a duplicate email."""


class MockAuthRepository:
    """In-memory async implementation of the user and session repository contracts."""

    def __init__(self) -> None:
        self._users_by_id: dict[UUID, UserRecord] = {}
        self._users_by_email: dict[str, UUID] = {}
        self._sessions_by_id: dict[UUID, SessionRecord] = {}
        self._sessions_by_token_hash: dict[str, UUID] = {}
        self.reset()

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    def reset(self) -> None:
        self._users_by_id.clear()
        self._users_by_email.clear()
        self._sessions_by_id.clear()
        self._sessions_by_token_hash.clear()
        self._seed_data()

    def snapshot_state(self) -> dict[str, Any]:
        return copy.deepcopy(
            {
                "users_by_id": self._users_by_id,
                "users_by_email": self._users_by_email,
                "sessions_by_id": self._sessions_by_id,
                "sessions_by_token_hash": self._sessions_by_token_hash,
            }
        )

    def restore_state(self, snapshot: dict[str, Any]) -> None:
        restored = copy.deepcopy(snapshot)
        self._users_by_id = restored["users_by_id"]
        self._users_by_email = restored["users_by_email"]
        self._sessions_by_id = restored["sessions_by_id"]
        self._sessions_by_token_hash = restored["sessions_by_token_hash"]

    def _seed_data(self) -> None:
        default_hash = _DEFAULT_SEED_PASSWORD_HASH
        seeded_users = (
            UserRecord(
                id=SEED_OWNER_ID,
                email="owner@pucket.dev",
                password_hash=default_hash,
                full_name="Project Owner",
                created_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
            ),
            UserRecord(
                id=SEED_COLLAB_ID,
                email="collab@pucket.dev",
                password_hash=default_hash,
                full_name="Project Collaborator",
                created_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
            ),
        )
        for user in seeded_users:
            self._users_by_id[user.id] = user
            self._users_by_email[user.email] = user.id

    @staticmethod
    def _normalize_email(email: str) -> str:
        return email.strip().casefold()

    async def get_by_email(self, email: str) -> UserRecord | None:
        user_id = self._users_by_email.get(self._normalize_email(email))
        return self._users_by_id.get(user_id) if user_id else None

    async def get_by_id(self, user_id: UUID) -> UserRecord | None:
        return self._users_by_id.get(user_id)

    async def get_by_ids(self, user_ids: Sequence[UUID]) -> dict[UUID, UserRecord]:
        if not user_ids:
            return {}
        return {
            uid: user
            for uid in user_ids
            if (user := self._users_by_id.get(uid)) is not None
        }

    async def create_user(
        self,
        email: str,
        password_hash: str,
        full_name: str | None = None,
        created_at: datetime | None = None,
    ) -> UserRecord:
        normalized_email = self._normalize_email(email)
        if normalized_email in self._users_by_email:
            raise DuplicateUserError(
                normalized_email,
                entity="user",
                field="email",
                value=normalized_email,
                constraint="uq_users_email",
            )
        record = UserRecord(
            id=uuid4(),
            email=normalized_email,
            password_hash=password_hash,
            full_name=full_name,
            created_at=created_at or self._now(),
        )
        self._users_by_id[record.id] = record
        self._users_by_email[normalized_email] = record.id
        return record

    async def create_session(
        self,
        user_id: UUID,
        token_hash: str,
        expires_at: datetime,
        created_at: datetime | None = None,
    ) -> SessionRecord:
        if token_hash in self._sessions_by_token_hash:
            raise DuplicateEntityError(
                entity="session",
                field="token_hash",
                value=token_hash,
                constraint="uq_sessions_token_hash",
            )
        record = SessionRecord(
            id=uuid4(),
            user_id=user_id,
            token_hash=token_hash,
            created_at=created_at or self._now(),
            expires_at=expires_at,
        )
        self._sessions_by_id[record.id] = record
        self._sessions_by_token_hash[token_hash] = record.id
        return record

    async def get_by_token_hash(self, token_hash: str) -> SessionRecord | None:
        session_id = self._sessions_by_token_hash.get(token_hash)
        return self._sessions_by_id.get(session_id) if session_id else None

    async def revoke(
        self,
        session_id: UUID,
        revoked_at: datetime | None = None,
    ) -> None:
        session = self._sessions_by_id.get(session_id)
        if session is not None and session.revoked_at is None:
            timestamp = revoked_at or self._now()
            self._sessions_by_id[session_id] = replace(
                session, revoked_at=max(timestamp, session.created_at)
            )
