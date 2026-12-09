from unittest.mock import AsyncMock

from fastapi import status

from main import app
from routers.prompt_version import get_prompt_version_service
from services.errors import NotFoundError
from repositories.mock.auth_mock_repository import SEED_OWNER_ID
from repositories.mock.project_mock_repository import SEED_PROJECT_ID


def test_cross_endpoint_prompt_and_version_lifecycle(
    client, owner_headers, fresh_project_id
):
    # 1. Create prompt -> creates v1
    create_prompt_resp = client.post(
        f"/projects/{fresh_project_id}/prompts",
        json={
            "name": "release-notes",
            "template": "Summarize commits v1: {{commits}}",
            "config": {"model": "gpt-4.1", "temperature": 0.2},
        },
        headers=owner_headers,
    )
    assert create_prompt_resp.status_code == status.HTTP_201_CREATED
    assert create_prompt_resp.json()["versions"][0]["version"] == 1

    # 2. Create v2 and v3 via version endpoint
    v2_resp = client.post(
        f"/projects/{fresh_project_id}/prompts/release-notes/versions",
        json={
            "template": "Summarize commits v2: {{commits}}",
            "config": {"model": "gpt-4.1", "temperature": 0.4},
            "change_summary": "More detailed summary",
        },
        headers=owner_headers,
    )
    assert v2_resp.status_code == status.HTTP_201_CREATED
    assert v2_resp.json()["version_number"] == 2
    assert v2_resp.json()["created_by"] == str(SEED_OWNER_ID)

    v3_resp = client.post(
        f"/projects/{fresh_project_id}/prompts/release-notes/versions",
        json={
            "template": "Summarize commits v3: {{commits}}",
            "config": {"model": "gpt-4.1", "temperature": 0.1},
            "change_summary": "Crisp bullet points",
        },
        headers=owner_headers,
    )
    assert v3_resp.status_code == status.HTTP_201_CREATED
    assert v3_resp.json()["version_number"] == 3

    # 3. Listing prompts reflects latest_version == 3
    prompts_resp = client.get(
        f"/projects/{fresh_project_id}/prompts",
        headers=owner_headers,
    )
    assert prompts_resp.status_code == status.HTTP_200_OK
    prompts_data = prompts_resp.json()
    assert prompts_data["pagination"]["total_items"] == 1
    assert prompts_data["items"][0]["name"] == "release-notes"
    assert prompts_data["items"][0]["latest_version"] == 3

    # 4. Version history returns newest first & paginates accurately
    page1_resp = client.get(
        f"/projects/{fresh_project_id}/prompts/release-notes/versions",
        params={"page": 1, "page_size": 2},
        headers=owner_headers,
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
    v1_resp = client.get(
        f"/projects/{fresh_project_id}/prompts/release-notes/versions/1",
        headers=owner_headers,
    )
    assert v1_resp.status_code == status.HTTP_200_OK
    assert v1_resp.json()["template"] == "Summarize commits v1: {{commits}}"
    assert v1_resp.json()["config"] == {"model": "gpt-4.1", "temperature": 0.2}

    # 6. Archiving prompt preserves version history
    archive_resp = client.delete(
        f"/projects/{fresh_project_id}/prompts/release-notes",
        headers=owner_headers,
    )
    assert archive_resp.status_code == status.HTTP_200_OK

    versions_after_archive = client.get(
        f"/projects/{fresh_project_id}/prompts/release-notes/versions",
        headers=owner_headers,
    )
    assert versions_after_archive.status_code == status.HTTP_200_OK
    assert [i["version_number"] for i in versions_after_archive.json()["items"]] == [
        3,
        2,
        1,
    ]


def test_version_endpoints_return_404_for_missing_prompt_or_version(
    client, owner_headers
):
    missing_prompt_create = client.post(
        f"/projects/{SEED_PROJECT_ID}/prompts/nonexistent/versions",
        json={"template": "Hello"},
        headers=owner_headers,
    )
    assert missing_prompt_create.status_code == status.HTTP_404_NOT_FOUND

    missing_prompt_list = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/nonexistent/versions",
        headers=owner_headers,
    )
    assert missing_prompt_list.status_code == status.HTTP_404_NOT_FOUND

    missing_version_get = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/versions/999",
        headers=owner_headers,
    )
    assert missing_version_get.status_code == status.HTTP_404_NOT_FOUND


def test_version_router_delegates_and_handles_not_found(client, owner_headers):
    mock_service = AsyncMock()
    mock_service.get_version.side_effect = NotFoundError("version missing")
    app.dependency_overrides[get_prompt_version_service] = lambda: mock_service

    resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/my-prompt/versions/1",
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND
    assert resp.json()["detail"] == "version missing"


def test_create_version_on_archived_prompt_returns_409(client, owner_headers):
    resp = client.post(
        f"/projects/{SEED_PROJECT_ID}/prompts/old-archived-prompt/versions",
        json={"template": "Should fail"},
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_409_CONFLICT


def test_get_version_by_label_resolves_assigned_version(client, owner_headers):
    assign_v1 = client.put(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/labels/production",
        json={"version_number": 1},
        headers=owner_headers,
    )
    assert assign_v1.status_code == status.HTTP_200_OK

    resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/versions/labels/production",
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["version_number"] == 1
    assert resp.json()["prompt_name"] == "code-reviewer"

    # Reassign label to v2 and verify resolution follows the updated pointer
    assign_v2 = client.put(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/labels/production",
        json={"version_number": 2},
        headers=owner_headers,
    )
    assert assign_v2.status_code == status.HTTP_200_OK

    resp_v2 = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/versions/labels/production",
        headers=owner_headers,
    )
    assert resp_v2.status_code == status.HTTP_200_OK
    assert resp_v2.json()["version_number"] == 2


def test_get_version_by_label_returns_404_for_missing_label_or_prompt(
    client, owner_headers
):
    missing_label = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/versions/labels/nonexistent",
        headers=owner_headers,
    )
    assert missing_label.status_code == status.HTTP_404_NOT_FOUND

    missing_prompt = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/nonexistent/versions/labels/production",
        headers=owner_headers,
    )
    assert missing_prompt.status_code == status.HTTP_404_NOT_FOUND


def test_get_version_by_label_delegates_and_handles_not_found(client, owner_headers):
    mock_service = AsyncMock()
    mock_service.get_version_by_label.side_effect = NotFoundError("label missing")
    app.dependency_overrides[get_prompt_version_service] = lambda: mock_service

    resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/my-prompt/versions/labels/staging",
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND
    assert resp.json()["detail"] == "label missing"
    mock_service.get_version_by_label.assert_awaited_once_with(
        project_id=SEED_PROJECT_ID,
        prompt_name="my-prompt",
        label_value="staging",
    )


def test_version_endpoints_invalid_slug_returns_422(client, owner_headers):
    bad_slug = "Invalid_Slug!"

    bad_label_resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/versions/labels/{bad_slug}",
        headers=owner_headers,
    )
    assert bad_label_resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    bad_prompt_list = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/{bad_slug}/versions",
        headers=owner_headers,
    )
    assert bad_prompt_list.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    bad_prompt_get = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/{bad_slug}/versions/1",
        headers=owner_headers,
    )
    assert bad_prompt_get.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    bad_prompt_create = client.post(
        f"/projects/{SEED_PROJECT_ID}/prompts/{bad_slug}/versions",
        json={"template": "Hello"},
        headers=owner_headers,
    )
    assert bad_prompt_create.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
