import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

APP_DIR = Path(__file__).resolve().parents[1] / "app"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from core.dependencies import get_prompt_repository  # noqa: E402
from main import app  # noqa: E402


@pytest.fixture(autouse=True)
def reset_mock_repository():
    """Ensure the shared in-memory repository starts clean for every test."""
    get_prompt_repository().reset()
    yield
    get_prompt_repository().reset()


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
