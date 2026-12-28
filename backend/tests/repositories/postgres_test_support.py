from __future__ import annotations

import os
from collections.abc import AsyncIterator, Callable
from uuid import UUID

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.db.session import create_engine, session_factory_for_engine
from app.repositories.postgres.unit_of_work import PostgresUnitOfWork
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol


def _resolve_test_database_url() -> str:
    url = os.getenv("TEST_DATABASE_URL", "").strip()
    if not url:
        pytest.skip(
            "TEST_DATABASE_URL is not set; skipping PostgreSQL integration tests."
        )
    db_name = make_url(url).database or ""
    if "test" not in db_name.lower():
        raise RuntimeError(
            f"Refusing to run destructive PostgreSQL tests against database "
            f"'{db_name}'. Use a dedicated test database containing 'test' "
            "(e.g. 'pucket_test')."
        )
    return url


@pytest_asyncio.fixture()
async def postgres_engine() -> AsyncIterator[AsyncEngine]:
    engine = create_engine(_resolve_test_database_url())
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture()
async def postgres_db(postgres_engine: AsyncEngine) -> AsyncEngine:
    """Reset the explicitly disposable test database before each integration test."""
    async with postgres_engine.begin() as connection:
        await connection.execute(
            text("TRUNCATE TABLE run_payloads, runs, users RESTART IDENTITY CASCADE")
        )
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


async def seed_user_records(
    uow_factory: Callable[[], UnitOfWorkProtocol], count: int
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
    uow_factory: Callable[[], UnitOfWorkProtocol], owner_ids: list[UUID]
) -> list[UUID]:
    async with uow_factory() as uow:
        projects = [
            await uow.projects.create_project(
                f"Postgres Fixture Project {index}", owner_id=owner_id
            )
            for index, owner_id in enumerate(owner_ids)
        ]
    return [project.id for project in projects]
