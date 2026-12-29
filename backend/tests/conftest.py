import asyncio
import sys
from pathlib import Path

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.dependencies import (  # noqa: E402
    get_api_key_repository,
    get_auth_repository,
    get_project_repository,
    get_prompt_repository,
    get_evaluation_repository,
    get_experiment_repository,
    get_unit_of_work as production_get_unit_of_work,
)
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def reset_mock_repository():
    """Ensure the shared in-memory repositories start clean for every test."""
    get_prompt_repository().reset()
    get_auth_repository().reset()
    get_api_key_repository().reset()
    get_project_repository().reset()
    get_evaluation_repository().reset()
    get_experiment_repository().reset()
    yield
    get_prompt_repository().reset()
    get_auth_repository().reset()
    get_api_key_repository().reset()
    get_project_repository().reset()
    get_evaluation_repository().reset()
    get_experiment_repository().reset()


@pytest.fixture()
def client():
    # HTTP unit tests intentionally exercise the seeded in-memory repositories.
    # PostgreSQL behavior is covered by the repository integration tests.
    app.dependency_overrides[production_get_unit_of_work] = (
        lambda: production_get_unit_of_work()
    )
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def owner_headers(client) -> dict[str, str]:
    resp = client.post(
        "/auth/login",
        json={"email": "owner@pucket.dev", "password": "password123"},
    )
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture()
def collab_headers(client) -> dict[str, str]:
    resp = client.post(
        "/auth/login",
        json={"email": "collab@pucket.dev", "password": "password123"},
    )
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture()
def fresh_project_id(client, owner_headers) -> str:
    """Create a brand-new empty project owned by the seeded owner."""
    resp = client.post(
        "/projects",
        json={"name": "Fresh Test Project"},
        headers=owner_headers,
    )
    return resp.json()["id"]
