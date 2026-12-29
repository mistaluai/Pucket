from dataclasses import dataclass
from datetime import datetime
from typing import Optional
from uuid import UUID


@dataclass(frozen=True)
class ApiKeyRecord:
    id: UUID
    project_id: UUID
    name: str
    key_prefix: str
    key_hash: str
    created_by: Optional[UUID]
    created_at: datetime
    last_used_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
