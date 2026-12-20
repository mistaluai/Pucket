from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class UserRecord:
    """Storage-independent user record shared by authentication and authorization."""

    id: UUID
    email: str
    password_hash: str
    full_name: str | None
    created_at: datetime
    is_active: bool = True


@dataclass(frozen=True)
class SessionRecord:
    """Storage-independent representation of an issued access-token session."""

    id: UUID
    user_id: UUID
    token_hash: str
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
