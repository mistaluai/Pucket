from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import status

from app.main import app
from app.models.constants import MAX_PAGE_NUMBER, MAX_PROMPT_LABELS
from app.routers.prompts import get_prompt_service
from app.services.errors import ConflictError, NotFoundError
from app.repositories.mock.auth_mock_repository import SEED_OWNER_ID
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID

# --- POST /projects/{project_id}/prompts ---


def test_create_prompt_success(client, owner_headers, fresh_project_id):
    payload = {
        "name": "code-reviewer",
        "template": "Review this diff: {{diff}}",
        "config": {"temperature": 0.2},
        "labels": ["staging", "production", "staging"],
    }

    response = client.post(
        f"/projects/{fresh_project_id}/prompts", json=payload, headers=owner_headers
    )

    assert response.status_code == status.HTTP_201_CREATED
    data = response.json()
    assert data["project_id"] == fresh_project_id
    assert data["name"] == "code-reviewer"
    assert data["archived"] is False
    assert data["created_at"]
    assert data["updated_at"]
    assert data["labels"] == {"production": 1, "staging": 1}
    assert len(data["versions"]) == 1
    assert data["versions"][0]["version"] == 1
    assert data["versions"][0]["template"] == "Review this diff: {{diff}}"
    assert data["versions"][0]["config"] == {"temperature": 0.2}
    assert "labels" not in data["versions"][0]


def test_create_prompt_minimal_payload_defaults(
    client, owner_headers, fresh_project_id
):
    payload = {
        "name": "a",  # Single-character valid slug boundary
        "template": "Minimal prompt",
    }

    response = client.post(
        f"/projects/{fresh_project_id}/prompts", json=payload, headers=owner_headers
    )

    assert response.status_code == status.HTTP_201_CREATED
    data = response.json()
    assert data["labels"] == {}
    version = data["versions"][0]
    assert version["config"] == {}
    assert "labels" not in version


@pytest.mark.parametrize(
    "bad_slug",
    [
        "",
        "a" * 101,  # exceeds max_length
        "Invalid_Slug!",
        "My-Prompt",  # uppercase letters
        "-leading-hyphen",  # leading hyphen
        "trailing-hyphen-",  # trailing hyphen
        "double--hyphen",  # consecutive hyphens
        "has space",  # whitespace
    ],
)
def test_create_prompt_invalid_slug_returns_422(client, bad_slug, owner_headers):
    payload = {
        "name": bad_slug,
        "template": "Hello {{name}}",
    }

    response = client.post(
        f"/projects/{SEED_PROJECT_ID}/prompts", json=payload, headers=owner_headers
    )

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    detail = response.json()["detail"]
    assert isinstance(detail, list)
    assert any(err["loc"] == ["body", "name"] for err in detail)


@pytest.mark.parametrize(
    "invalid_payload",
    [
        {"name": "valid-slug", "template": ""},  # empty template
        {"name": "valid-slug"},  # missing template
        {"template": "Hello {{name}}"},  # missing name
        {},  # empty body
        {"name": "valid-slug", "template": "hi", "config": "not-a-dict"},
        {"name": "valid-slug", "template": "hi", "labels": "not-a-list"},
        {"name": "valid-slug", "template": "hi", "labels": [""]},
        {"name": "valid-slug", "template": "hi", "labels": ["Invalid_Label!"]},
        {"name": "valid-slug", "template": "hi", "labels": ["-leading-hyphen"]},
        {"name": "valid-slug", "template": "   "},  # whitespace-only template
        {"name": "valid-slug", "template": "\n\t  "},  # newlines/tabs-only template
        {"name": "valid-slug", "template": "hi", "labels": ["latest"]},
        {"name": "valid-slug", "template": "hi", "labels": ["1"]},
        {"name": "valid-slug", "template": "hi", "labels": ["01"]},
        {
            "name": "valid-slug",
            "template": "hi",
            "labels": [f"lbl-{i}" for i in range(MAX_PROMPT_LABELS + 1)],
        },
    ],
)
def test_create_prompt_schema_validation_returns_422(
    client, invalid_payload, owner_headers
):
    response = client.post(
        f"/projects/{SEED_PROJECT_ID}/prompts",
        json=invalid_payload,
        headers=owner_headers,
    )

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_create_prompt_preserves_template_surrounding_whitespace(
    client, owner_headers, fresh_project_id
):
    payload = {
        "name": "spaced-prompt",
        "template": "  Hello {{name}}\n",
    }

    response = client.post(
        f"/projects/{fresh_project_id}/prompts", json=payload, headers=owner_headers
    )

    assert response.status_code == status.HTTP_201_CREATED
    assert response.json()["versions"][0]["template"] == "  Hello {{name}}\n"


def test_create_prompt_conflict_returns_409(client, fresh_project_id, owner_headers):
    payload = {
        "name": "existing-prompt",
        "template": "Hello {{name}}",
    }

    first_response = client.post(
        f"/projects/{fresh_project_id}/prompts", json=payload, headers=owner_headers
    )
    assert first_response.status_code == status.HTTP_201_CREATED

    conflict_response = client.post(
        f"/projects/{fresh_project_id}/prompts", json=payload, headers=owner_headers
    )

    assert conflict_response.status_code == status.HTTP_409_CONFLICT
    assert "already exists" in conflict_response.json()["detail"].lower()


# --- GET /projects/{project_id}/prompts ---


def test_list_prompts_default_excludes_archived(client, owner_headers):
    response = client.get(f"/projects/{SEED_PROJECT_ID}/prompts", headers=owner_headers)

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["pagination"] == {
        "page": 1,
        "page_size": 10,
        "total_items": 4,
        "total_pages": 1,
    }
    names = [item["name"] for item in data["items"]]
    assert names == [
        "staging-bot",
        "draft-classifier",
        "code-reviewer",
        "welcome-email",
    ]
    assert all("versions" not in item for item in data["items"])
    assert data["items"][0]["latest_version"] == 1
    assert data["items"][0]["labels"] == {"staging": 1}
    assert data["items"][1]["latest_version"] == 1
    assert data["items"][1]["labels"] == {}
    assert data["items"][2]["latest_version"] == 2
    assert data["items"][2]["labels"] == {}
    assert data["items"][3]["latest_version"] == 1
    assert data["items"][3]["labels"] == {"production": 1}


def test_list_prompts_include_archived_and_pagination(client, owner_headers):
    response = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts",
        params={"page": 2, "page_size": 3, "include_archived": True},
        headers=owner_headers,
    )

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["pagination"] == {
        "page": 2,
        "page_size": 3,
        "total_items": 5,
        "total_pages": 2,
    }
    assert len(data["items"]) == 2
    archived_items = [
        item for item in data["items"] if item["name"] == "old-archived-prompt"
    ]
    assert len(archived_items) == 1
    assert archived_items[0]["archived"] is True


def test_list_prompts_page_beyond_total_returns_empty_items(client, owner_headers):
    response = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts",
        params={"page": 99, "page_size": 10},
        headers=owner_headers,
    )

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["items"] == []
    assert data["pagination"] == {
        "page": 99,
        "page_size": 10,
        "total_items": 4,
        "total_pages": 1,
    }


def test_list_prompts_empty_project_returns_zero_total_pages(
    client, owner_headers, fresh_project_id
):
    response = client.get(
        f"/projects/{fresh_project_id}/prompts", headers=owner_headers
    )

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["items"] == []
    assert data["pagination"] == {
        "page": 1,
        "page_size": 10,
        "total_items": 0,
        "total_pages": 0,
    }


@pytest.mark.parametrize(
    "bad_params",
    [
        {"page": 0},
        {"page": -1},
        {"page": MAX_PAGE_NUMBER + 1},
        {"page_size": 0},
        {"page_size": 101},
        {"page": "abc"},
        {"include_archived": "not-a-bool"},
    ],
)
def test_list_prompts_invalid_query_params_return_422(
    client, bad_params, owner_headers
):
    response = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts", params=bad_params, headers=owner_headers
    )

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


# --- DELETE /projects/{project_id}/prompts/{prompt_name} ---


def test_archive_prompt_success(client, owner_headers):
    response = client.delete(
        f"/projects/{SEED_PROJECT_ID}/prompts/draft-classifier", headers=owner_headers
    )

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["status"] == "archived"
    assert data["project_id"] == str(SEED_PROJECT_ID)
    assert data["prompt_name"] == "draft-classifier"
    assert isinstance(data["archived_at"], str) and len(data["archived_at"]) > 0

    listed = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts", headers=owner_headers
    ).json()
    assert all(item["name"] != "draft-classifier" for item in listed["items"])


def test_archive_prompt_not_found_returns_404(client, owner_headers):
    response = client.delete(
        f"/projects/{SEED_PROJECT_ID}/prompts/missing-prompt", headers=owner_headers
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert "not found" in response.json()["detail"].lower()


def test_archive_prompt_invalid_slug_returns_422(client, owner_headers):
    response = client.delete(
        f"/projects/{SEED_PROJECT_ID}/prompts/Invalid_Slug!", headers=owner_headers
    )
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


@pytest.mark.parametrize("protected_prompt", ["welcome-email", "staging-bot"])
def test_archive_prompt_active_labels_conflict_returns_409(
    client, protected_prompt, owner_headers
):
    response = client.delete(
        f"/projects/{SEED_PROJECT_ID}/prompts/{protected_prompt}", headers=owner_headers
    )

    assert response.status_code == status.HTTP_409_CONFLICT
    assert "active labels" in response.json()["detail"].lower()


# --- Router Delegation & Error Mapping ---


def test_router_delegates_and_maps_service_errors_via_dependency_override(
    client, owner_headers
):
    mock_service = AsyncMock()
    mock_service.create_prompt_with_v1.return_value = {
        "project_id": SEED_PROJECT_ID,
        "name": "my-prompt",
        "archived": False,
        "created_at": "2026-12-07T00:00:00Z",
        "updated_at": "2026-12-07T00:00:00Z",
        "labels": {},
        "versions": [
            {
                "version": 1,
                "template": "hi",
                "config": {},
                "created_at": "2026-12-07T00:00:00Z",
            }
        ],
    }
    mock_service.list_prompts.return_value = {
        "items": [],
        "pagination": {
            "page": 1,
            "page_size": 5,
            "total_items": 0,
            "total_pages": 0,
        },
    }
    mock_service.archive_prompt.side_effect = [
        {
            "status": "archived",
            "project_id": SEED_PROJECT_ID,
            "prompt_name": "ok-prompt",
            "archived_at": "2026-12-07T00:00:00Z",
        },
        NotFoundError("not here"),
        ConflictError("cannot archive"),
    ]
    app.dependency_overrides[get_prompt_service] = lambda: mock_service

    # 1. Create delegation
    create_resp = client.post(
        f"/projects/{SEED_PROJECT_ID}/prompts",
        json={"name": "my-prompt", "template": "hi"},
        headers=owner_headers,
    )
    assert create_resp.status_code == status.HTTP_201_CREATED
    assert create_resp.json()["name"] == "my-prompt"
    mock_service.create_prompt_with_v1.assert_awaited_once_with(
        project_id=SEED_PROJECT_ID,
        name="my-prompt",
        template="hi",
        config={},
        labels=[],
        created_by=SEED_OWNER_ID,
        created_by_type="user",
    )

    # 2. List delegation
    list_resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts",
        params={"page": 1, "page_size": 5},
        headers=owner_headers,
    )
    assert list_resp.status_code == status.HTTP_200_OK
    mock_service.list_prompts.assert_awaited_once_with(
        project_id=SEED_PROJECT_ID,
        page=1,
        page_size=5,
        include_archived=False,
    )

    # 3. Archive delegation (200, 404, 409)
    ok_resp = client.delete(
        f"/projects/{SEED_PROJECT_ID}/prompts/ok-prompt", headers=owner_headers
    )
    assert ok_resp.status_code == status.HTTP_200_OK
    assert ok_resp.json()["status"] == "archived"

    not_found_resp = client.delete(
        f"/projects/{SEED_PROJECT_ID}/prompts/foo", headers=owner_headers
    )
    assert not_found_resp.status_code == status.HTTP_404_NOT_FOUND
    assert not_found_resp.json()["detail"] == "not here"

    conflict_resp = client.delete(
        f"/projects/{SEED_PROJECT_ID}/prompts/bar", headers=owner_headers
    )
    assert conflict_resp.status_code == status.HTTP_409_CONFLICT
    assert conflict_resp.json()["detail"] == "cannot archive"

    assert mock_service.archive_prompt.await_count == 3
    mock_service.archive_prompt.assert_any_await(
        project_id=SEED_PROJECT_ID, prompt_name="ok-prompt"
    )


@pytest.mark.parametrize(
    ("exc", "expected_status"),
    [
        (NotFoundError("project missing"), status.HTTP_404_NOT_FOUND),
        (ConflictError("already exists"), status.HTTP_409_CONFLICT),
    ],
)
def test_global_exception_handlers_cover_all_prompt_routes(
    client, exc, expected_status, owner_headers
):
    mock_service = AsyncMock()
    mock_service.create_prompt_with_v1.side_effect = exc
    mock_service.list_prompts.side_effect = exc
    mock_service.archive_prompt.side_effect = exc
    app.dependency_overrides[get_prompt_service] = lambda: mock_service

    create_resp = client.post(
        f"/projects/{SEED_PROJECT_ID}/prompts",
        json={"name": "my-prompt", "template": "hi"},
        headers=owner_headers,
    )
    list_resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts", headers=owner_headers
    )
    archive_resp = client.delete(
        f"/projects/{SEED_PROJECT_ID}/prompts/my-prompt", headers=owner_headers
    )

    for resp in (create_resp, list_resp, archive_resp):
        assert resp.status_code == expected_status
        assert resp.json()["detail"] == str(exc)


# --- RBAC Enforcement ---


def test_prompts_routes_enforce_auth_and_membership(client, collab_headers):
    # 1. Missing token -> 401 Unauthorized across all prompt endpoints
    assert (
        client.get(f"/projects/{SEED_PROJECT_ID}/prompts").status_code
        == status.HTTP_401_UNAUTHORIZED
    )
    assert (
        client.post(
            f"/projects/{SEED_PROJECT_ID}/prompts",
            json={"name": "unauth-prompt", "template": "Hello"},
        ).status_code
        == status.HTTP_401_UNAUTHORIZED
    )
    assert (
        client.delete(
            f"/projects/{SEED_PROJECT_ID}/prompts/draft-classifier"
        ).status_code
        == status.HTTP_401_UNAUTHORIZED
    )

    # 2. Project collaborator -> 200 OK
    collab_resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts", headers=collab_headers
    )
    assert collab_resp.status_code == status.HTTP_200_OK

    # 3. Missing project -> 404 Not Found
    missing_resp = client.get(f"/projects/{uuid4()}/prompts", headers=collab_headers)
    assert missing_resp.status_code == status.HTTP_404_NOT_FOUND

    # 4. Authenticated non-member -> 403 Forbidden across all prompt endpoints
    reg_resp = client.post(
        "/auth/register",
        json={"email": "stranger@example.com", "password": "securepassword123"},
    )
    assert reg_resp.status_code == status.HTTP_201_CREATED

    login_resp = client.post(
        "/auth/login",
        json={"email": "stranger@example.com", "password": "securepassword123"},
    )
    assert login_resp.status_code == status.HTTP_200_OK
    stranger_headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    assert (
        client.get(
            f"/projects/{SEED_PROJECT_ID}/prompts", headers=stranger_headers
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        client.post(
            f"/projects/{SEED_PROJECT_ID}/prompts",
            json={"name": "stranger-prompt", "template": "Hello"},
            headers=stranger_headers,
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        client.delete(
            f"/projects/{SEED_PROJECT_ID}/prompts/draft-classifier",
            headers=stranger_headers,
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )


def test_get_single_prompt_and_restore_lifecycle(client, owner_headers):
    # GET active prompt with labels
    active = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/welcome-email", headers=owner_headers
    )
    assert active.status_code == status.HTTP_200_OK
    assert active.json()["name"] == "welcome-email"
    assert active.json()["archived"] is False
    assert active.json()["labels"] == {"production": 1}

    # GET archived prompt directly works
    archived = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/old-archived-prompt",
        headers=owner_headers,
    )
    assert archived.status_code == status.HTTP_200_OK
    assert archived.json()["archived"] is True

    # Missing prompt -> 404; invalid slug -> 422
    assert (
        client.get(
            f"/projects/{SEED_PROJECT_ID}/prompts/does-not-exist",
            headers=owner_headers,
        ).status_code
        == status.HTTP_404_NOT_FOUND
    )
    assert (
        client.get(
            f"/projects/{SEED_PROJECT_ID}/prompts/Bad_Slug!",
            headers=owner_headers,
        ).status_code
        == status.HTTP_422_UNPROCESSABLE_CONTENT
    )

    # Restore archived prompt -> active again and accepts new versions
    restored = client.post(
        f"/projects/{SEED_PROJECT_ID}/prompts/old-archived-prompt/restore",
        headers=owner_headers,
    )
    assert restored.status_code == status.HTTP_200_OK
    assert restored.json()["archived"] is False
    assert restored.json()["name"] == "old-archived-prompt"

    # Restoring missing prompt -> 404
    assert (
        client.post(
            f"/projects/{SEED_PROJECT_ID}/prompts/missing-prompt/restore",
            headers=owner_headers,
        ).status_code
        == status.HTTP_404_NOT_FOUND
    )

    # Specific error codes on archive conflicts
    active_labels_conflict = client.delete(
        f"/projects/{SEED_PROJECT_ID}/prompts/welcome-email", headers=owner_headers
    )
    assert active_labels_conflict.status_code == status.HTTP_409_CONFLICT
    assert active_labels_conflict.json()["code"] == "PROMPT_HAS_ACTIVE_LABELS"

    running_exp_conflict = client.delete(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer", headers=owner_headers
    )
    assert running_exp_conflict.status_code == status.HTTP_409_CONFLICT
    assert running_exp_conflict.json()["code"] == "PROMPT_HAS_RUNNING_EXPERIMENT"
