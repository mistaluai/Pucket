from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import status

from app.core.dependencies import get_prompt_label_service
from app.main import app
from app.models.constants import PG_INTEGER_MAX
from app.schemas.labels import AssignPromptLabelRequest
from app.services.errors import ConflictError, NotFoundError
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID

# --- PUT /projects/{project_id}/prompts/{prompt_name}/labels/{label_value} ---


def test_assign_label_creates_and_updates_pointer(client, owner_headers):
    create_resp = client.put(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/labels/production",
        json={"version_number": 1},
        headers=owner_headers,
    )
    assert create_resp.status_code == status.HTTP_200_OK
    assert create_resp.json() == {
        "status": "assigned",
        "project_id": str(SEED_PROJECT_ID),
        "prompt_name": "code-reviewer",
        "label_value": "production",
        "version_number": 1,
    }

    update_resp = client.put(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/labels/production",
        json={"version_number": 2},
        headers=owner_headers,
    )
    assert update_resp.status_code == status.HTTP_200_OK
    assert update_resp.json() == {
        "status": "updated",
        "project_id": str(SEED_PROJECT_ID),
        "prompt_name": "code-reviewer",
        "label_value": "production",
        "version_number": 2,
    }

    prompts_resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts", headers=owner_headers
    )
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
        {"version_number": PG_INTEGER_MAX + 1},
    ],
)
def test_assign_label_invalid_payload_returns_422(
    client, invalid_payload, owner_headers
):
    resp = client.put(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/labels/production",
        json=invalid_payload,
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


@pytest.mark.parametrize(
    "bad_slug",
    [
        "a" * 101,
        "Invalid_Label!",
        "Production",
        "-leading-hyphen",
        "trailing-hyphen-",
        "double--hyphen",
        "has space",
    ],
)
def test_assign_and_delete_label_invalid_slug_returns_422(
    client, bad_slug, owner_headers
):
    put_bad_label = client.put(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/labels/{bad_slug}",
        json={"version_number": 1},
        headers=owner_headers,
    )
    assert put_bad_label.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    # Verify invalid label was not persisted and GET /prompts still succeeds
    prompts_resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts", headers=owner_headers
    )
    assert prompts_resp.status_code == status.HTTP_200_OK

    put_bad_prompt = client.put(
        f"/projects/{SEED_PROJECT_ID}/prompts/{bad_slug}/labels/production",
        json={"version_number": 1},
        headers=owner_headers,
    )
    assert put_bad_prompt.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    del_bad_label = client.delete(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/labels/{bad_slug}",
        headers=owner_headers,
    )
    assert del_bad_label.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    del_bad_prompt = client.delete(
        f"/projects/{SEED_PROJECT_ID}/prompts/{bad_slug}/labels/production",
        headers=owner_headers,
    )
    assert del_bad_prompt.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_assign_label_missing_prompt_or_version_returns_404(client, owner_headers):
    missing_prompt = client.put(
        f"/projects/{SEED_PROJECT_ID}/prompts/nonexistent/labels/production",
        json={"version_number": 1},
        headers=owner_headers,
    )
    assert missing_prompt.status_code == status.HTTP_404_NOT_FOUND

    missing_version = client.put(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/labels/production",
        json={"version_number": 99},
        headers=owner_headers,
    )
    assert missing_version.status_code == status.HTTP_404_NOT_FOUND


def test_assign_label_archived_prompt_returns_409(client, owner_headers):
    resp = client.put(
        f"/projects/{SEED_PROJECT_ID}/prompts/old-archived-prompt/labels/production",
        json={"version_number": 1},
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_409_CONFLICT


# --- DELETE /projects/{project_id}/prompts/{prompt_name}/labels/{label_value} ---


def test_delete_label_removes_pointer_and_allows_archiving(client, owner_headers):
    delete_resp = client.delete(
        f"/projects/{SEED_PROJECT_ID}/prompts/welcome-email/labels/production",
        headers=owner_headers,
    )
    assert delete_resp.status_code == status.HTTP_200_OK
    assert delete_resp.json() == {
        "status": "deleted",
        "project_id": str(SEED_PROJECT_ID),
        "prompt_name": "welcome-email",
        "label_value": "production",
    }

    prompts_resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts", headers=owner_headers
    )
    by_name = {item["name"]: item for item in prompts_resp.json()["items"]}
    assert by_name["welcome-email"]["labels"] == {}

    archive_resp = client.delete(
        f"/projects/{SEED_PROJECT_ID}/prompts/welcome-email", headers=owner_headers
    )
    assert archive_resp.status_code == status.HTTP_200_OK


def test_delete_label_missing_prompt_or_label_returns_404(client, owner_headers):
    missing_prompt = client.delete(
        f"/projects/{SEED_PROJECT_ID}/prompts/nonexistent/labels/production",
        headers=owner_headers,
    )
    assert missing_prompt.status_code == status.HTTP_404_NOT_FOUND

    missing_label = client.delete(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/labels/production",
        headers=owner_headers,
    )
    assert missing_label.status_code == status.HTTP_404_NOT_FOUND


def test_delete_label_archived_prompt_returns_409(client, owner_headers):
    resp = client.delete(
        f"/projects/{SEED_PROJECT_ID}/prompts/old-archived-prompt/labels/production",
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_409_CONFLICT


# --- Delegation & Error Mapping ---


def test_label_router_delegates_and_maps_errors(client, owner_headers):
    mock_service = AsyncMock()
    mock_service.assign_label.return_value = {
        "status": "assigned",
        "project_id": SEED_PROJECT_ID,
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
        f"/projects/{SEED_PROJECT_ID}/prompts/my-prompt/labels/prod",
        json={"version_number": 2},
        headers=owner_headers,
    )
    assert put_resp.status_code == status.HTTP_200_OK
    mock_service.assign_label.assert_awaited_once_with(
        project_id=SEED_PROJECT_ID,
        prompt_name="my-prompt",
        label_value="prod",
        request=AssignPromptLabelRequest(version_number=2),
    )

    del_not_found = client.delete(
        f"/projects/{SEED_PROJECT_ID}/prompts/my-prompt/labels/prod",
        headers=owner_headers,
    )
    assert del_not_found.status_code == status.HTTP_404_NOT_FOUND
    assert del_not_found.json()["detail"] == "label missing"

    del_conflict = client.delete(
        f"/projects/{SEED_PROJECT_ID}/prompts/my-prompt/labels/prod",
        headers=owner_headers,
    )
    assert del_conflict.status_code == status.HTTP_409_CONFLICT
    assert del_conflict.json()["detail"] == "prompt archived"


@pytest.mark.parametrize("reserved_label", ["latest", "0", "1", "01", "42"])
def test_assign_and_delete_label_reserved_or_numeric_returns_422(
    client, reserved_label, owner_headers
):
    put_resp = client.put(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/labels/{reserved_label}",
        json={"version_number": 1},
        headers=owner_headers,
    )
    assert put_resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    del_resp = client.delete(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/labels/{reserved_label}",
        headers=owner_headers,
    )
    assert del_resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_label_routes_enforce_auth_and_rbac(client, collab_headers):
    url = f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/labels/staging"

    # Missing token -> 401
    assert (
        client.put(url, json={"version_number": 1}).status_code
        == status.HTTP_401_UNAUTHORIZED
    )
    assert client.delete(url).status_code == status.HTTP_401_UNAUTHORIZED

    # Collaborator -> 200
    assert (
        client.put(url, json={"version_number": 1}, headers=collab_headers).status_code
        == status.HTTP_200_OK
    )
    assert client.delete(url, headers=collab_headers).status_code == status.HTTP_200_OK

    # Missing project -> 404
    assert (
        client.put(
            f"/projects/{uuid4()}/prompts/code-reviewer/labels/staging",
            json={"version_number": 1},
            headers=collab_headers,
        ).status_code
        == status.HTTP_404_NOT_FOUND
    )

    # Authenticated non-member -> 403
    client.post(
        "/auth/register",
        json={"email": "outsider-label@example.com", "password": "securepassword123"},
    )
    login_resp = client.post(
        "/auth/login",
        json={"email": "outsider-label@example.com", "password": "securepassword123"},
    )
    outsider_headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}
    assert (
        client.put(
            url, json={"version_number": 1}, headers=outsider_headers
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        client.delete(url, headers=outsider_headers).status_code
        == status.HTTP_403_FORBIDDEN
    )
