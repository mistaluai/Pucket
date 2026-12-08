from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
from typing import Dict, Optional
from uuid import UUID, uuid4

SEED_OWNER_ID = UUID("11111111-1111-1111-1111-111111111111")
SEED_COLLAB_ID = UUID("22222222-2222-2222-2222-222222222222")


@dataclass(frozen=True)
class UserRecord:
    """In-memory representation of a registered user."""

    id: UUID
    email: str
    password_hash: str
    full_name: Optional[str]
    created_at: datetime


class MockAuthRepository:
    """Shared in-memory mock repository for users and active access tokens."""

    def __init__(self) -> None:
        self._users_by_id: Dict[UUID, UserRecord] = {}
        self._users_by_email: Dict[str, UUID] = {}
        self._tokens: Dict[str, UUID] = {}
        self._seed_data()

    def reset(self) -> None:
        """Restore the repository to its initial seeded state."""
        self._users_by_id.clear()
        self._users_by_email.clear()
        self._tokens.clear()
        self._seed_data()

    def _seed_data(self) -> None:
        """Populate default users linked to seeded projects."""
        default_hash = hashlib.sha256("password123".encode("utf-8")).hexdigest()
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

    def create_user(
        self,
        email: str,
        password_hash: str,
        full_name: Optional[str] = None,
    ) -> UserRecord:
        """Create and store a new user record."""
        normalized_email = email.strip().lower()
        if normalized_email in self._users_by_email:
            raise ValueError(f"User with email '{normalized_email}' already exists.")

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

    def get_user_by_email(self, email: str) -> Optional[UserRecord]:
        """Retrieve a user by normalized email."""
        user_id = self._users_by_email.get(email.strip().lower())
        if user_id is None:
            return None
        return self._users_by_id.get(user_id)

    def get_user_by_id(self, user_id: UUID) -> Optional[UserRecord]:
        """Retrieve a user by ID."""
        return self._users_by_id.get(user_id)

    def create_token(self, user_id: UUID) -> str:
        """Issue and store a new mock bearer token for a user."""
        token = f"mock-token-{uuid4()}"
        self._tokens[token] = user_id
        return token

    def get_user_by_token(self, token: str) -> Optional[UserRecord]:
        """Resolve an access token to its owning user."""
        user_id = self._tokens.get(token)
        if user_id is None:
            return None
        return self._users_by_id.get(user_id)
