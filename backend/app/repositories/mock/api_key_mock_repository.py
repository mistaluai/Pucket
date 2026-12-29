from __future__ import annotations

import copy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from app.interfaces.repositories.errors import DuplicateEntityError
from app.models.api_key import ApiKeyRecord
from app.repositories.cursor import decode_cursor, encode_cursor

if TYPE_CHECKING:
    from app.interfaces.repositories.project_repository import ProjectRepositoryProtocol


class MockApiKeyRepository:
    """In-memory async implementation of ApiKeyRepositoryProtocol."""

    def __init__(
        self,
        project_repository: ProjectRepositoryProtocol | None = None,
    ) -> None:
        self.project_repository = project_repository
        self._keys_by_id: dict[UUID, ApiKeyRecord] = {}
        self._keys_by_hash: dict[str, UUID] = {}

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def _aware(value: datetime, field_name: str) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{field_name} must be timezone-aware.")
        return value

    def reset(self) -> None:
        self._keys_by_id.clear()
        self._keys_by_hash.clear()

    def snapshot_state(self) -> dict[str, Any]:
        return copy.deepcopy(
            {
                "keys_by_id": self._keys_by_id,
                "keys_by_hash": self._keys_by_hash,
            }
        )

    def restore_state(self, snapshot: dict[str, Any]) -> None:
        restored = copy.deepcopy(snapshot)
        self._keys_by_id = restored["keys_by_id"]
        self._keys_by_hash = restored["keys_by_hash"]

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
        normalized_name = name.strip()
        if not normalized_name:
            raise ValueError("API key name cannot be empty.")
        if not key_prefix:
            raise ValueError("API key prefix cannot be empty.")
        if key_hash in self._keys_by_hash:
            raise DuplicateEntityError(
                entity="api_key",
                field="key_hash",
                constraint="uq_api_keys_key_hash",
            )
        for existing in self._keys_by_id.values():
            if (
                existing.project_id == project_id
                and existing.revoked_at is None
                and existing.name == normalized_name
            ):
                raise DuplicateEntityError(
                    f"API key '{normalized_name}' already exists in project '{project_id}'.",
                    entity="api_key",
                    field="name",
                    value=normalized_name,
                    constraint="uq_api_keys_project_name_live",
                )
        timestamp = (
            self._aware(created_at, "created_at")
            if created_at is not None
            else self._now()
        )
        record = ApiKeyRecord(
            id=api_key_id or uuid4(),
            project_id=project_id,
            name=normalized_name,
            key_prefix=key_prefix,
            key_hash=key_hash,
            created_by=created_by,
            created_at=timestamp,
        )
        self._keys_by_id[record.id] = record
        self._keys_by_hash[key_hash] = record.id
        return copy.copy(record)

    async def get_by_id(
        self, project_id: UUID, api_key_id: UUID
    ) -> ApiKeyRecord | None:
        record = self._keys_by_id.get(api_key_id)
        if record is None or record.project_id != project_id:
            return None
        return copy.copy(record)

    async def get_by_key_hash(self, key_hash: str) -> ApiKeyRecord | None:
        api_key_id = self._keys_by_hash.get(key_hash)
        if api_key_id is None:
            return None
        record = self._keys_by_id.get(api_key_id)
        if record is None:
            return None
        if self.project_repository is not None:
            if await self.project_repository.get_project(record.project_id) is None:
                return None
        return copy.copy(record)

    async def list_api_keys(
        self,
        project_id: UUID,
        *,
        include_revoked: bool = False,
        cursor: str | None = None,
        limit: int = 50,
    ) -> tuple[list[ApiKeyRecord], str | None]:
        if not 1 <= limit <= 100:
            raise ValueError("API key limit must be between 1 and 100.")
        records = [
            copy.copy(key)
            for key in self._keys_by_id.values()
            if key.project_id == project_id
            and (include_revoked or key.revoked_at is None)
        ]
        records.sort(key=lambda key: (key.created_at, str(key.id)), reverse=True)
        if cursor:
            cursor_time, cursor_id = decode_cursor(cursor)
            records = [
                key
                for key in records
                if (key.created_at, str(key.id)) < (cursor_time, str(cursor_id))
            ]
        page = records[:limit]
        next_cursor = (
            encode_cursor(page[-1].created_at, page[-1].id)
            if len(records) > limit
            else None
        )
        return page, next_cursor

    async def revoke(
        self,
        project_id: UUID,
        api_key_id: UUID,
        *,
        revoked_at: datetime | None = None,
    ) -> ApiKeyRecord | None:
        record = self._keys_by_id.get(api_key_id)
        if record is None or record.project_id != project_id:
            return None
        if record.revoked_at is None:
            timestamp = (
                self._aware(revoked_at, "revoked_at")
                if revoked_at is not None
                else self._now()
            )
            record = replace(record, revoked_at=max(timestamp, record.created_at))
            self._keys_by_id[api_key_id] = record
        return copy.copy(record)

    async def touch_last_used(
        self,
        api_key_id: UUID,
        *,
        used_at: datetime,
        min_interval_seconds: int = 300,
    ) -> bool:
        timestamp = self._aware(used_at, "used_at")
        record = self._keys_by_id.get(api_key_id)
        if record is None or record.revoked_at is not None:
            return False
        if (
            record.last_used_at is not None
            and record.last_used_at
            > timestamp - timedelta(seconds=min_interval_seconds)
        ):
            return False
        self._keys_by_id[api_key_id] = replace(record, last_used_at=timestamp)
        return True
