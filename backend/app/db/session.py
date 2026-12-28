from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings


def create_engine(database_url: str | None = None) -> AsyncEngine:
    """Create the async PostgreSQL engine used by application repositories."""
    url = database_url or get_settings().database_url
    return create_async_engine(url, pool_pre_ping=True)


def session_factory_for_engine(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create sessions from the application-owned engine."""
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
