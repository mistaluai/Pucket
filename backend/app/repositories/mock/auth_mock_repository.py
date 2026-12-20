from datetime import datetime, timedelta, timezone
import hashlib
from typing import Dict
from uuid import UUID, uuid4

from pwdlib import PasswordHash

from app.schemas.auth import SessionRecord, UserRecord
from app.interfaces.repositories.errors import DuplicateEntityError

SEED_OWNER_ID = UUID("11111111-1111-1111-1111-111111111111")
SEED_COLLAB_ID = UUID("22222222-2222-2222-2222-222222222222")

_password_hasher = PasswordHash.recommended()
_DEFAULT_SEED_PASSWORD_HASH = _password_hasher.hash("password123")


class DuplicateUserError(DuplicateEntityError):
    """Raised when a repository cannot create a duplicate email."""


class MockAuthRepository:
    """In-memory implementation of the user and session repository interfaces."""

    def __init__(self) -> None:
        self._users_by_id: Dict[UUID, UserRecord] = {}
        self._users_by_email: Dict[str, UUID] = {}
        self._sessions_by_id: Dict[UUID, SessionRecord] = {}
        self._sessions_by_token_hash: Dict[str, UUID] = {}
        self.reset()

    def reset(self) -> None:
        self._users_by_id.clear()
        self._users_by_email.clear()
        self._sessions_by_id.clear()
        self._sessions_by_token_hash.clear()
        self._seed_data()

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

    def get_by_email(self, email: str) -> UserRecord | None:
        user_id = self._users_by_email.get(self._normalize_email(email))
        return self._users_by_id.get(user_id) if user_id else None

    def get_by_id(self, user_id: UUID) -> UserRecord | None:
        return self._users_by_id.get(user_id)

    def create_user(
        self,
        email: str,
        password_hash: str,
        full_name: str | None = None,
    ) -> UserRecord:
        normalized_email = self._normalize_email(email)
        if normalized_email in self._users_by_email:
            raise DuplicateUserError(normalized_email)
        record = UserRecord(
            id=uuid4(),
            email=normalized_email,
            password_hash=password_hash,
            full_name=full_name,
            created_at=datetime.now(timezone.utc),
        )
        self._users_by_id[record.id] = record
        self._users_by_email[normalized_email] = record.id
        return record

    def create_session(
        self, user_id: UUID, token_hash: str, expires_at: datetime
    ) -> SessionRecord:
        record = SessionRecord(
            id=uuid4(),
            user_id=user_id,
            token_hash=token_hash,
            created_at=datetime.now(timezone.utc),
            expires_at=expires_at,
        )
        self._sessions_by_id[record.id] = record
        self._sessions_by_token_hash[token_hash] = record.id
        return record

    def get_by_token_hash(self, token_hash: str) -> SessionRecord | None:
        session_id = self._sessions_by_token_hash.get(token_hash)
        return self._sessions_by_id.get(session_id) if session_id else None

    def revoke(self, session_id: UUID) -> None:
        session = self._sessions_by_id.get(session_id)
        if session is not None and session.revoked_at is None:
            self._sessions_by_id[session_id] = session.model_copy(
                update={"revoked_at": datetime.now(timezone.utc)}
            )

    # Compatibility methods used by existing project services and tests.
    def get_user_by_email(self, email: str) -> UserRecord | None:
        return self.get_by_email(email)

    def get_user_by_id(self, user_id: UUID) -> UserRecord | None:
        return self.get_by_id(user_id)

    def create_token(self, user_id: UUID) -> str:
        token = f"mock-token-{uuid4()}"
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        self.create_session(
            user_id=user_id,
            token_hash=token_hash,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
        )
        return token

    def get_user_by_token(self, token: str) -> UserRecord | None:
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        session = self.get_by_token_hash(token_hash)
        if session is None or session.revoked_at is not None:
            return None
        if session.expires_at <= datetime.now(timezone.utc):
            return None
        return self.get_by_id(session.user_id)
