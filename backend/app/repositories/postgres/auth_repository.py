from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Session, User
from app.interfaces.repositories.auth_repository import AuthRepositoryProtocol
from app.models.auth import SessionRecord, UserRecord
from app.repositories.postgres.errors import translate_integrity_error
from app.repositories.postgres.mappers import session_to_record, user_to_record

from collections.abc import Sequence


class PostgresAuthRepository(AuthRepositoryProtocol):
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @staticmethod
    def _aware(value: datetime, field_name: str) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{field_name} must be timezone-aware.")
        return value

    async def _flush_translated(self, row: User | Session) -> None:
        """Flush a potentially conflicting write without aborting the outer tx.

        Existing pending work is flushed before opening the savepoint. The new
        row is added only inside the savepoint because ``begin_nested()``
        performs an unconditional autoflush on entry.
        """
        await self.session.flush()
        try:
            async with self.session.begin_nested():
                self.session.add(row)
                await self.session.flush()
        except IntegrityError as exc:
            translated = translate_integrity_error(exc)
            if translated:
                raise translated from exc
            raise

    async def get_by_email(self, email: str) -> UserRecord | None:
        normalized_email = email.strip().casefold()
        row = await self.session.scalar(
            select(User).where(User.email == normalized_email)
        )
        return user_to_record(row) if row else None

    async def get_by_id(self, user_id: UUID) -> UserRecord | None:
        row = await self.session.get(User, user_id)
        return user_to_record(row) if row else None

    async def create_user(
        self,
        email: str,
        password_hash: str,
        full_name: str | None = None,
        created_at: datetime | None = None,
    ) -> UserRecord:
        row = User(
            id=uuid4(),
            email=email.strip().casefold(),
            password_hash=password_hash,
            full_name=full_name.strip() or None if full_name is not None else None,
            created_at=(
                self._aware(created_at, "created_at")
                if created_at is not None
                else datetime.now(timezone.utc)
            ),
        )
        await self._flush_translated(row)
        return user_to_record(row)

    async def get_by_ids(self, user_ids: Sequence[UUID]) -> dict[UUID, UserRecord]:
        if not user_ids:
            return {}
        rows = (
            await self.session.scalars(select(User).where(User.id.in_(user_ids)))
        ).all()
        return {row.id: user_to_record(row) for row in rows}

    async def create_session(
        self,
        user_id: UUID,
        token_hash: str,
        expires_at: datetime,
        created_at: datetime | None = None,
    ) -> SessionRecord:
        normalized_created_at = (
            self._aware(created_at, "created_at")
            if created_at is not None
            else datetime.now(timezone.utc)
        )
        normalized_expires_at = self._aware(expires_at, "expires_at")
        if normalized_expires_at <= normalized_created_at:
            raise ValueError("expires_at must be later than created_at.")
        row = Session(
            id=uuid4(),
            user_id=user_id,
            token_hash=token_hash,
            expires_at=normalized_expires_at,
            created_at=normalized_created_at,
        )
        await self._flush_translated(row)
        return session_to_record(row)

    async def get_by_token_hash(self, token_hash: str) -> SessionRecord | None:
        row = await self.session.scalar(
            select(Session).where(Session.token_hash == token_hash)
        )
        return session_to_record(row) if row else None

    async def revoke(
        self, session_id: UUID, revoked_at: datetime | None = None
    ) -> None:
        timestamp = (
            self._aware(revoked_at, "revoked_at")
            if revoked_at is not None
            else datetime.now(timezone.utc)
        )
        await self.session.execute(
            update(Session)
            .where(Session.id == session_id, Session.revoked_at.is_(None))
            .values(revoked_at=func.greatest(timestamp, Session.created_at))
        )
