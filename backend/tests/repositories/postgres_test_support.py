from __future__ import annotations

import os
from collections.abc import Callable
from uuid import UUID

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.db.session import create_engine, session_factory_for_engine
from app.repositories.postgres.unit_of_work import PostgresUnitOfWork


TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg_async://pucket:pucket@localhost:5432/pucket",
)


@pytest_asyncio.fixture()
async def postgres_engine() -> AsyncEngine:
    engine = create_engine(TEST_DATABASE_URL)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture()
async def postgres_db(postgres_engine: AsyncEngine) -> AsyncEngine:
    """Reset the explicitly disposable test database before each integration test."""
    async with postgres_engine.begin() as connection:
        await connection.execute(text("TRUNCATE TABLE users RESTART IDENTITY CASCADE"))
    return postgres_engine


@pytest.fixture()
def postgres_session_factory(
    postgres_db: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    return session_factory_for_engine(postgres_db)


@pytest.fixture()
def postgres_uow_factory(
    postgres_session_factory: async_sessionmaker[AsyncSession],
) -> Callable[[], PostgresUnitOfWork]:
    return lambda: PostgresUnitOfWork(postgres_session_factory)


async def seed_users(
    uow_factory: Callable[[], PostgresUnitOfWork], user_ids: list[UUID]
) -> None:
    async with uow_factory() as uow:
        for index, user_id in enumerate(user_ids):
            await uow.auth.create_user(
                email=f"postgres-user-{index}-{user_id}@example.com",
                password_hash="test-hash",
            )
            # The repository owns UUID generation, so callers that need stable
            # foreign-key IDs should use the returned record instead.


async def seed_user_records(
    uow_factory: Callable[[], PostgresUnitOfWork], count: int
) -> list[UUID]:
    async with uow_factory() as uow:
        records = [
            await uow.auth.create_user(
                email=f"postgres-owner-{index}@example.com",
                password_hash="test-hash",
            )
            for index in range(count)
        ]
    return [record.id for record in records]


async def seed_projects(
    uow_factory: Callable[[], PostgresUnitOfWork], owner_ids: list[UUID]
) -> list[UUID]:
    async with uow_factory() as uow:
        projects = [
            await uow.projects.create_project(
                f"Postgres Fixture Project {index}", owner_id=owner_id
            )
            for index, owner_id in enumerate(owner_ids)
        ]
    return [project.id for project in projects]
