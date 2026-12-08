from unittest.mock import AsyncMock

import pytest
from fastapi import status

from main import app
from routers.prompts import get_prompt_service
from services.errors import ConflictError, NotFoundError


@pytest.fixture(autouse=True)
def clear_dependency_overrides():
    """Ensures dependency overrides never leak between tests."""
    yield
    app.dependency_overrides.clear()


# --- POST /projects/{project_id}/prompts ---


def test_create_prompt_success(client):
    payload = {
        "name": "code-reviewer",
        "template": "Review this diff: {{diff}}",
        "config": {"temperature": 0.2},
        "labels": ["staging", "production", "staging"],
    }

    response = client.post("/projects/proj-1/prompts", json=payload)

    assert response.status_code == status.HTTP_201_CREATED
    data = response.json()
    assert data["project_id"] == "proj-1"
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


def test_create_prompt_minimal_payload_defaults(client):
    payload = {
        "name": "a",  # Single-character valid slug boundary
        "template": "Minimal prompt",
    }

    response = client.post("/projects/proj-1/prompts", json=payload)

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
        "a" * 101,         # exceeds max_length
        "Invalid_Slug!",
        "My-Prompt",       # uppercase letters
        "-leading-hyphen", # leading hyphen
        "trailing-hyphen-",# trailing hyphen
        "double--hyphen",  # consecutive hyphens
        "has space",       # whitespace
    ],
)
def test_create_prompt_invalid_slug_returns_422(client, bad_slug):
    payload = {
        "name": bad_slug,
        "template": "Hello {{name}}",
    }

    response = client.post("/projects/proj-1/prompts", json=payload)

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    detail = response.json()["detail"]
    assert isinstance(detail, list)
    assert any(err["loc"] == ["body", "name"] for err in detail)


@pytest.mark.parametrize(
    "invalid_payload",
    [
        {"name": "valid-slug", "template": ""},       # empty template
        {"name": "valid-slug"},                       # missing template
        {"template": "Hello {{name}}"},               # missing name
        {},                                           # empty body
        {"name": "valid-slug", "template": "hi", "config": "not-a-dict"},
        {"name": "valid-slug", "template": "hi", "labels": "not-a-list"},
        {"name": "valid-slug", "template": "hi", "labels": [""]},
        {"name": "valid-slug", "template": "hi", "labels": ["Invalid_Label!"]},
        {"name": "valid-slug", "template": "hi", "labels": ["-leading-hyphen"]},
    ],
)
def test_create_prompt_schema_validation_returns_422(client, invalid_payload):
    response = client.post("/projects/proj-1/prompts", json=invalid_payload)

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_create_prompt_conflict_returns_409(client):
    payload = {
        "name": "existing-prompt",
        "template": "Hello {{name}}",
    }

    first_response = client.post("/projects/proj-1/prompts", json=payload)
    assert first_response.status_code == status.HTTP_201_CREATED

    conflict_response = client.post("/projects/proj-1/prompts", json=payload)

    assert conflict_response.status_code == status.HTTP_409_CONFLICT
    assert "already exists" in conflict_response.json()["detail"].lower()


# --- GET /projects/{project_id}/prompts ---


def test_list_prompts_default_excludes_archived(client):
    response = client.get("/projects/project-123/prompts")

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["total"] == 4
    assert data["page"] == 1
    assert data["page_size"] == 10
    assert data["total_pages"] == 1
    names = [item["name"] for item in data["items"]]
    assert names == ["welcome-email", "draft-classifier", "code-reviewer", "staging-bot"]
    assert all("versions" not in item for item in data["items"])
    assert data["items"][0]["latest_version"] == 1
    assert data["items"][0]["labels"] == {"production": 1}
    assert data["items"][1]["latest_version"] == 1
    assert data["items"][1]["labels"] == {}
    assert data["items"][2]["latest_version"] == 2
    assert data["items"][3]["labels"] == {"staging": 1}


def test_list_prompts_include_archived_and_pagination(client):
    response = client.get(
        "/projects/project-123/prompts",
        params={"page": 2, "page_size": 3, "include_archived": True},
    )

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["total"] == 5
    assert data["page"] == 2
    assert data["page_size"] == 3
    assert data["total_pages"] == 2
    assert len(data["items"]) == 2
    archived_items = [item for item in data["items"] if item["name"] == "old-archived-prompt"]
    assert len(archived_items) == 1
    assert archived_items[0]["archived"] is True


def test_list_prompts_page_beyond_total_returns_empty_items(client):
    response = client.get(
        "/projects/project-123/prompts",
        params={"page": 99, "page_size": 10},
    )

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["items"] == []
    assert data["total"] == 4
    assert data["page"] == 99
    assert data["total_pages"] == 1


@pytest.mark.parametrize(
    "bad_params",
    [
        {"page": 0},
        {"page": -1},
        {"page_size": 0},
        {"page_size": 101},
        {"page": "abc"},
        {"include_archived": "not-a-bool"},
    ],
)
def test_list_prompts_invalid_query_params_return_422(client, bad_params):
    response = client.get("/projects/proj-1/prompts", params=bad_params)

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


# --- DELETE /projects/{project_id}/prompts/{prompt_name} ---


def test_archive_prompt_success(client):
    response = client.delete("/projects/project-123/prompts/draft-classifier")

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["status"] == "archived"
    assert data["project_id"] == "project-123"
    assert data["prompt_name"] == "draft-classifier"
    assert isinstance(data["archived_at"], str) and len(data["archived_at"]) > 0

    listed = client.get("/projects/project-123/prompts").json()
    assert all(item["name"] != "draft-classifier" for item in listed["items"])


def test_archive_prompt_not_found_returns_404(client):
    response = client.delete("/projects/project-123/prompts/missing-prompt")

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert "not found" in response.json()["detail"].lower()


@pytest.mark.parametrize("protected_prompt", ["welcome-email", "staging-bot"])
def test_archive_prompt_active_labels_conflict_returns_409(client, protected_prompt):
    response = client.delete(f"/projects/project-123/prompts/{protected_prompt}")

    assert response.status_code == status.HTTP_409_CONFLICT
    assert "active labels" in response.json()["detail"].lower()


# --- Router Delegation & Error Mapping ---


def test_router_delegates_and_maps_service_errors_via_dependency_override(client):
    mock_service = AsyncMock()
    mock_service.create_prompt_with_v1.return_value = {
        "project_id": "p1",
        "name": "my-prompt",
        "archived": False,
        "created_at": "2026-12-07T00:00:00Z",
        "updated_at": "2026-12-07T00:00:00Z",
        "labels": {},
        "versions": [{"version": 1, "template": "hi", "config": {}, "created_at": "2026-12-07T00:00:00Z"}],
    }
    mock_service.list_prompts.return_value = {
        "items": [],
        "total": 0,
        "page": 1,
        "page_size": 5,
        "total_pages": 1,
    }
    mock_service.archive_prompt.side_effect = [
        {"status": "archived", "project_id": "p1", "prompt_name": "ok-prompt", "archived_at": "2026-12-07T00:00:00Z"},
        NotFoundError("not here"),
        ConflictError("cannot archive"),
    ]
    app.dependency_overrides[get_prompt_service] = lambda: mock_service

    # 1. Create delegation
    create_resp = client.post(
        "/projects/p1/prompts",
        json={"name": "my-prompt", "template": "hi"},
    )
    assert create_resp.status_code == status.HTTP_201_CREATED
    assert create_resp.json()["name"] == "my-prompt"
    mock_service.create_prompt_with_v1.assert_awaited_once_with(
        project_id="p1",
        name="my-prompt",
        template="hi",
        config={},
        labels=[],
    )

    # 2. List delegation
    list_resp = client.get("/projects/p1/prompts", params={"page": 1, "page_size": 5})
    assert list_resp.status_code == status.HTTP_200_OK
    mock_service.list_prompts.assert_awaited_once_with(
        project_id="p1",
        page=1,
        page_size=5,
        include_archived=False,
    )

    # 3. Archive delegation (200, 404, 409)
    ok_resp = client.delete("/projects/p1/prompts/ok-prompt")
    assert ok_resp.status_code == status.HTTP_200_OK
    assert ok_resp.json()["status"] == "archived"

    not_found_resp = client.delete("/projects/p1/prompts/foo")
    assert not_found_resp.status_code == status.HTTP_404_NOT_FOUND
    assert not_found_resp.json()["detail"] == "not here"

    conflict_resp = client.delete("/projects/p1/prompts/bar")
    assert conflict_resp.status_code == status.HTTP_409_CONFLICT
    assert conflict_resp.json()["detail"] == "cannot archive"

    assert mock_service.archive_prompt.await_count == 3
    mock_service.archive_prompt.assert_any_await(project_id="p1", prompt_name="ok-prompt")


@pytest.mark.parametrize(
    ("exc", "expected_status"),
    [
        (NotFoundError("project missing"), status.HTTP_404_NOT_FOUND),
        (ConflictError("already exists"), status.HTTP_409_CONFLICT),
    ],
)
def test_global_exception_handlers_cover_all_prompt_routes(client, exc, expected_status):
    mock_service = AsyncMock()
    mock_service.create_prompt_with_v1.side_effect = exc
    mock_service.list_prompts.side_effect = exc
    mock_service.archive_prompt.side_effect = exc
    app.dependency_overrides[get_prompt_service] = lambda: mock_service

    create_resp = client.post(
        "/projects/missing-proj/prompts",
        json={"name": "my-prompt", "template": "hi"},
    )
    list_resp = client.get("/projects/missing-proj/prompts")
    archive_resp = client.delete("/projects/missing-proj/prompts/my-prompt")

    for resp in (create_resp, list_resp, archive_resp):
        assert resp.status_code == expected_status
        assert resp.json()["detail"] == str(exc)