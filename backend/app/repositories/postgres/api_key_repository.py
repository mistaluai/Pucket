from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ApiKey, Project
from app.interfaces.repositories.api_key_repository import ApiKeyRepositoryProtocol
from app.models.api_key import ApiKeyRecord
from app.repositories.cursor import decode_cursor, encode_cursor
from app.repositories.postgres.errors import translate_integrity_error
from app.repositories.postgres.mappers import api_key_to_record


class PostgresApiKeyRepository(ApiKeyRepositoryProtocol):
    """PostgreSQL persistence for project API keys."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @staticmethod
    def _aware(value: datetime, field_name: str) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{field_name} must be timezone-aware.")
        return value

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
        timestamp = (
            self._aware(created_at, "created_at")
            if created_at is not None
            else datetime.now(timezone.utc)
        )
        row = ApiKey(
            id=api_key_id or uuid4(),
            project_id=project_id,
            name=normalized_name,
            key_prefix=key_prefix,
            key_hash=key_hash,
            created_by=created_by,
            created_at=timestamp,
        )
        await self.session.flush()
        try:
            async with self.session.begin_nested():
                self.session.add(row)
                await self.session.flush()
        except IntegrityError as exc:
            translated = translate_integrity_error(exc)
            if translated is not None:
                raise translated from exc
            raise
        return api_key_to_record(row)

    async def get_by_id(
        self, project_id: UUID, api_key_id: UUID
    ) -> ApiKeyRecord | None:
        row = await self.session.scalar(
            select(ApiKey).where(
                ApiKey.id == api_key_id,
                ApiKey.project_id == project_id,
            )
        )
        return api_key_to_record(row) if row is not None else None

    async def get_by_key_hash(self, key_hash: str) -> ApiKeyRecord | None:
        row = await self.session.scalar(
            select(ApiKey)
            .join(Project, Project.id == ApiKey.project_id)
            .where(ApiKey.key_hash == key_hash, Project.deleted_at.is_(None))
        )
        return api_key_to_record(row) if row is not None else None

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
        query = select(ApiKey).where(ApiKey.project_id == project_id)
        if not include_revoked:
            query = query.where(ApiKey.revoked_at.is_(None))
        if cursor:
            cursor_time, cursor_id = decode_cursor(cursor)
            query = query.where(
                or_(
                    ApiKey.created_at < cursor_time,
                    and_(ApiKey.created_at == cursor_time, ApiKey.id < cursor_id),
                )
            )
        rows = (
            await self.session.scalars(
                query.order_by(ApiKey.created_at.desc(), ApiKey.id.desc()).limit(
                    limit + 1
                )
            )
        ).all()
        has_more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = (
            encode_cursor(rows[-1].created_at, rows[-1].id) if has_more else None
        )
        return [api_key_to_record(row) for row in rows], next_cursor

    async def revoke(
        self,
        project_id: UUID,
        api_key_id: UUID,
        *,
        revoked_at: datetime | None = None,
    ) -> ApiKeyRecord | None:
        timestamp = (
            self._aware(revoked_at, "revoked_at")
            if revoked_at is not None
            else datetime.now(timezone.utc)
        )
        row = await self.session.scalar(
            select(ApiKey)
            .where(ApiKey.id == api_key_id, ApiKey.project_id == project_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None:
            return None
        if row.revoked_at is None:
            row.revoked_at = max(timestamp, row.created_at)
            await self.session.flush()
        return api_key_to_record(row)

    async def touch_last_used(
        self,
        api_key_id: UUID,
        *,
        used_at: datetime,
        min_interval_seconds: int = 300,
    ) -> bool:
        timestamp = self._aware(used_at, "used_at")
        cutoff = timestamp - timedelta(seconds=min_interval_seconds)
        result = await self.session.execute(
            update(ApiKey)
            .where(
                ApiKey.id == api_key_id,
                ApiKey.revoked_at.is_(None),
                or_(ApiKey.last_used_at.is_(None), ApiKey.last_used_at <= cutoff),
            )
            .values(last_used_at=timestamp)
        )
        return bool(getattr(result, "rowcount", 0))
