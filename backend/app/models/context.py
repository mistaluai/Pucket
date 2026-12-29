from dataclasses import dataclass
from typing import Optional
from uuid import UUID

from app.models.constants import ActorType


@dataclass(frozen=True)
class ExecutionContext:
    """Verified actor context attached to a project-scoped operation."""

    actor_type: ActorType
    actor_id: UUID
    project_id: UUID
    user_id: Optional[UUID] = None
    api_key_id: Optional[UUID] = None

    def __post_init__(self) -> None:
        if self.actor_type == "user":
            if self.user_id != self.actor_id or self.api_key_id is not None:
                raise ValueError(
                    "User ExecutionContext must set user_id == actor_id and api_key_id=None."
                )
        elif self.actor_type == "api_key":
            if self.api_key_id != self.actor_id or self.user_id is not None:
                raise ValueError(
                    "API key ExecutionContext must set api_key_id == actor_id and user_id=None."
                )
        else:
            raise ValueError(
                f"Unsupported ExecutionContext actor_type: '{self.actor_type}'."
            )
