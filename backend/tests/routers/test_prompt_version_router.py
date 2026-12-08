from unittest.mock import AsyncMock

import pytest
from fastapi import status

from main import app
from routers.prompt_version import get_prompt_version_service
from services.errors import NotFoundError


@pytest.fixture(autouse=True)
def clear_dependency_overrides():
    """Ensure dependency overrides never leak between tests."""
    yield
    app.dependency_overrides.clear()


def test_cross_endpoint_prompt_and_version_lifecycle(client):
    # 1. Create prompt -> creates v1
    create_prompt_resp = client.post(
        "/projects/proj-int/prompts",
        json={
            "name": "release-notes",
            "template": "Summarize commits v1: {{commits}}",
            "config": {"model": "gpt-4.1", "temperature": 0.2},
        },
    )
    assert create_prompt_resp.status_code == status.HTTP_201_CREATED
    assert create_prompt_resp.json()["versions"][0]["version"] == 1

    # 2. Create v2 and v3 via version endpoint
    v2_resp = client.post(
        "/projects/proj-int/prompts/release-notes/versions",
        json={
            "template": "Summarize commits v2: {{commits}}",
            "config": {"model": "gpt-4.1", "temperature": 0.4},
            "change_summary": "More detailed summary",
        },
    )
    assert v2_resp.status_code == status.HTTP_201_CREATED
    assert v2_resp.json()["version_number"] == 2

    v3_resp = client.post(
        "/projects/proj-int/prompts/release-notes/versions",
        json={
            "template": "Summarize commits v3: {{commits}}",
            "config": {"model": "gpt-4.1", "temperature": 0.1},
            "change_summary": "Crisp bullet points",
        },
    )
    assert v3_resp.status_code == status.HTTP_201_CREATED
    assert v3_resp.json()["version_number"] == 3

    # 3. Listing prompts reflects latest_version == 3
    prompts_resp = client.get("/projects/proj-int/prompts")
    assert prompts_resp.status_code == status.HTTP_200_OK
    prompts_data = prompts_resp.json()
    assert prompts_data["total"] == 1
    assert prompts_data["items"][0]["name"] == "release-notes"
    assert prompts_data["items"][0]["latest_version"] == 3

    # 4. Version history returns newest first & paginates accurately
    page1_resp = client.get(
        "/projects/proj-int/prompts/release-notes/versions",
        params={"page": 1, "page_size": 2},
    )
    assert page1_resp.status_code == status.HTTP_200_OK
    page1 = page1_resp.json()
    assert [item["version_number"] for item in page1["items"]] == [3, 2]
    assert page1["pagination"] == {
        "page": 1,
        "page_size": 2,
        "total_items": 3,
        "total_pages": 2,
    }

    # 5. Retrieving v1 confirms it was never mutated
    v1_resp = client.get("/projects/proj-int/prompts/release-notes/versions/1")
    assert v1_resp.status_code == status.HTTP_200_OK
    assert v1_resp.json()["template"] == "Summarize commits v1: {{commits}}"
    assert v1_resp.json()["config"] == {"model": "gpt-4.1", "temperature": 0.2}

    # 6. Archiving prompt preserves version history
    archive_resp = client.delete("/projects/proj-int/prompts/release-notes")
    assert archive_resp.status_code == status.HTTP_200_OK

    versions_after_archive = client.get(
        "/projects/proj-int/prompts/release-notes/versions"
    )
    assert versions_after_archive.status_code == status.HTTP_200_OK
    assert [i["version_number"] for i in versions_after_archive.json()["items"]] == [
        3,
        2,
        1,
    ]


def test_version_endpoints_return_404_for_missing_prompt_or_version(client):
    missing_prompt_create = client.post(
        "/projects/project-123/prompts/nonexistent/versions",
        json={"template": "Hello"},
    )
    assert missing_prompt_create.status_code == status.HTTP_404_NOT_FOUND

    missing_prompt_list = client.get(
        "/projects/project-123/prompts/nonexistent/versions"
    )
    assert missing_prompt_list.status_code == status.HTTP_404_NOT_FOUND

    missing_version_get = client.get(
        "/projects/project-123/prompts/code-reviewer/versions/999"
    )
    assert missing_version_get.status_code == status.HTTP_404_NOT_FOUND


def test_version_router_delegates_and_handles_not_found(client):
    mock_service = AsyncMock()
    mock_service.get_version.side_effect = NotFoundError("version missing")
    app.dependency_overrides[get_prompt_version_service] = lambda: mock_service

    resp = client.get("/projects/p1/prompts/my-prompt/versions/1")
    assert resp.status_code == status.HTTP_404_NOT_FOUND
    assert resp.json()["detail"] == "version missing"


def test_create_version_on_archived_prompt_returns_409(client):
    resp = client.post(
        "/projects/project-123/prompts/old-archived-prompt/versions",
        json={"template": "Should fail"},
    )
    assert resp.status_code == status.HTTP_409_CONFLICT
