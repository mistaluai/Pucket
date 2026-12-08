from unittest.mock import AsyncMock

import pytest
from fastapi import status

from core.dependencies import get_prompt_label_service
from main import app
from schemas.labels import AssignPromptLabelRequest
from services.errors import ConflictError, NotFoundError


@pytest.fixture(autouse=True)
def clear_dependency_overrides():
    """Ensure dependency overrides never leak between tests."""
    yield
    app.dependency_overrides.clear()


# --- PUT /projects/{project_id}/prompts/{prompt_name}/labels/{label_value} ---


def test_assign_label_creates_and_updates_pointer(client):
    create_resp = client.put(
        "/projects/project-123/prompts/code-reviewer/labels/production",
        json={"version_number": 1},
    )
    assert create_resp.status_code == status.HTTP_200_OK
    assert create_resp.json() == {
        "status": "assigned",
        "project_id": "project-123",
        "prompt_name": "code-reviewer",
        "label_value": "production",
        "version_number": 1,
    }

    update_resp = client.put(
        "/projects/project-123/prompts/code-reviewer/labels/production",
        json={"version_number": 2},
    )
    assert update_resp.status_code == status.HTTP_200_OK
    assert update_resp.json() == {
        "status": "updated",
        "project_id": "project-123",
        "prompt_name": "code-reviewer",
        "label_value": "production",
        "version_number": 2,
    }

    prompts_resp = client.get("/projects/project-123/prompts")
    assert prompts_resp.status_code == status.HTTP_200_OK
    by_name = {item["name"]: item for item in prompts_resp.json()["items"]}
    assert by_name["code-reviewer"]["labels"] == {"production": 2}


@pytest.mark.parametrize(
    "invalid_payload",
    [
        {},
        {"version_number": 0},
        {"version_number": -1},
        {"version_number": "two"},
    ],
)
def test_assign_label_invalid_payload_returns_422(client, invalid_payload):
    resp = client.put(
        "/projects/project-123/prompts/code-reviewer/labels/production",
        json=invalid_payload,
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_assign_label_missing_prompt_or_version_returns_404(client):
    missing_prompt = client.put(
        "/projects/project-123/prompts/nonexistent/labels/production",
        json={"version_number": 1},
    )
    assert missing_prompt.status_code == status.HTTP_404_NOT_FOUND

    missing_version = client.put(
        "/projects/project-123/prompts/code-reviewer/labels/production",
        json={"version_number": 99},
    )
    assert missing_version.status_code == status.HTTP_404_NOT_FOUND


def test_assign_label_archived_prompt_returns_409(client):
    resp = client.put(
        "/projects/project-123/prompts/old-archived-prompt/labels/production",
        json={"version_number": 1},
    )
    assert resp.status_code == status.HTTP_409_CONFLICT


# --- DELETE /projects/{project_id}/prompts/{prompt_name}/labels/{label_value} ---


def test_delete_label_removes_pointer_and_allows_archiving(client):
    delete_resp = client.delete(
        "/projects/project-123/prompts/welcome-email/labels/production"
    )
    assert delete_resp.status_code == status.HTTP_200_OK
    assert delete_resp.json() == {
        "status": "deleted",
        "project_id": "project-123",
        "prompt_name": "welcome-email",
        "label_value": "production",
    }

    prompts_resp = client.get("/projects/project-123/prompts")
    by_name = {item["name"]: item for item in prompts_resp.json()["items"]}
    assert by_name["welcome-email"]["labels"] == {}

    archive_resp = client.delete("/projects/project-123/prompts/welcome-email")
    assert archive_resp.status_code == status.HTTP_200_OK


def test_delete_label_missing_prompt_or_label_returns_404(client):
    missing_prompt = client.delete(
        "/projects/project-123/prompts/nonexistent/labels/production"
    )
    assert missing_prompt.status_code == status.HTTP_404_NOT_FOUND

    missing_label = client.delete(
        "/projects/project-123/prompts/code-reviewer/labels/production"
    )
    assert missing_label.status_code == status.HTTP_404_NOT_FOUND


def test_delete_label_archived_prompt_returns_409(client):
    resp = client.delete(
        "/projects/project-123/prompts/old-archived-prompt/labels/production"
    )
    assert resp.status_code == status.HTTP_409_CONFLICT


# --- Delegation & Error Mapping ---


def test_label_router_delegates_and_maps_errors(client):
    mock_service = AsyncMock()
    mock_service.assign_label.return_value = {
        "status": "assigned",
        "project_id": "p1",
        "prompt_name": "my-prompt",
        "label_value": "prod",
        "version_number": 2,
    }
    mock_service.delete_label.side_effect = [
        NotFoundError("label missing"),
        ConflictError("prompt archived"),
    ]
    app.dependency_overrides[get_prompt_label_service] = lambda: mock_service

    put_resp = client.put(
        "/projects/p1/prompts/my-prompt/labels/prod",
        json={"version_number": 2},
    )
    assert put_resp.status_code == status.HTTP_200_OK
    mock_service.assign_label.assert_awaited_once_with(
        project_id="p1",
        prompt_name="my-prompt",
        label_value="prod",
        request=AssignPromptLabelRequest(version_number=2),
    )

    del_not_found = client.delete("/projects/p1/prompts/my-prompt/labels/prod")
    assert del_not_found.status_code == status.HTTP_404_NOT_FOUND
    assert del_not_found.json()["detail"] == "label missing"

    del_conflict = client.delete("/projects/p1/prompts/my-prompt/labels/prod")
    assert del_conflict.status_code == status.HTTP_409_CONFLICT
    assert del_conflict.json()["detail"] == "prompt archived"
