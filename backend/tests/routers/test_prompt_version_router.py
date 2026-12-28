from unittest.mock import AsyncMock
from uuid import uuid4

from fastapi import status

from app.main import app
from app.models.constants import MAX_PAGE_NUMBER, PG_INTEGER_MAX
from app.routers.prompt_version import get_prompt_version_service
from app.services.errors import NotFoundError
from app.repositories.mock.auth_mock_repository import SEED_OWNER_ID
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID

import pytest
from app.core.dependencies import get_prompt_comparison_service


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
    assert v2_resp.json()["created_by_type"] == "user"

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


@pytest.mark.parametrize("blank_template", ["", "   ", "\n\t  "])
def test_create_version_blank_template_returns_422(
    client, owner_headers, blank_template
):
    resp = client.post(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/versions",
        json={"template": blank_template},
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_create_version_preserves_template_surrounding_whitespace(
    client, owner_headers
):
    resp = client.post(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/versions",
        json={"template": "  Review this diff: {{diff}}\n"},
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_201_CREATED
    assert resp.json()["template"] == "  Review this diff: {{diff}}\n"


@pytest.mark.parametrize("reserved_label", ["latest", "0", "1", "01", "42"])
def test_get_version_by_label_reserved_or_numeric_returns_422(
    client, owner_headers, reserved_label
):
    resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/versions/labels/{reserved_label}",
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


# --- GET /projects/{project_id}/prompts/{prompt_name}/versions/compare ---


def test_compare_versions_by_number_label_and_latest(client, owner_headers):
    # Assign production label to v1 of seeded code-reviewer (which has v1 and v2)
    assign_resp = client.put(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/labels/production",
        json={"version_number": 1},
        headers=owner_headers,
    )
    assert assign_resp.status_code == status.HTTP_200_OK

    resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/versions/compare",
        params={"base": "production", "target": "latest"},
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_200_OK
    data = resp.json()
    assert data["project_id"] == str(SEED_PROJECT_ID)
    assert data["prompt_name"] == "code-reviewer"
    assert data["has_changes"] is True
    assert data["base"]["ref"] == "production"
    assert data["base"]["resolved_by"] == "label"
    assert data["base"]["version_number"] == 1
    assert data["base"]["created_by_type"] == "user"
    assert data["target"]["ref"] == "latest"
    assert data["target"]["resolved_by"] == "latest"
    assert data["target"]["version_number"] == 2
    assert data["template_diff"]["has_changes"] is True
    assert data["config_diff"]["has_changes"] is True
    assert data["config_diff"]["changed"] == {
        "max_tokens": {"base": 1000, "target": 2000},
        "temperature": {"base": 0.5, "target": 0.3},
    }


def test_compare_identical_versions_returns_no_changes(client, owner_headers):
    resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/welcome-email/versions/compare",
        params={"base": "1", "target": "production"},
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_200_OK
    data = resp.json()
    assert data["has_changes"] is False
    assert data["template_diff"]["has_changes"] is False
    assert data["template_diff"]["unified_diff"] == ""
    assert data["config_diff"]["has_changes"] is False


@pytest.mark.parametrize(
    "params",
    [
        {"base": "1", "target": "99"},
        {"base": "0", "target": "1"},
        {"base": "missing-label", "target": "1"},
    ],
)
def test_compare_missing_refs_or_prompt_returns_404(client, owner_headers, params):
    resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/versions/compare",
        params=params,
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND

    missing_prompt = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/nonexistent/versions/compare",
        params={"base": "1", "target": "latest"},
        headers=owner_headers,
    )
    assert missing_prompt.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"base": "1"},
        {"target": "2"},
        {"base": "", "target": "2"},
        {"base": "1", "target": ""},
        {"base": "   ", "target": "2"},
        {"base": "1", "target": "\t\n"},
        {"base": "1" * 101, "target": "2"},
        {"base": "1" * 5000, "target": "2"},
        {"base": "production\x00", "target": "2"},
    ],
)
def test_compare_missing_or_empty_query_params_return_422(
    client, owner_headers, params
):
    resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/versions/compare",
        params=params,
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_compare_delegates_and_maps_not_found(client, owner_headers):
    mock_service = AsyncMock()
    mock_service.compare_versions.side_effect = NotFoundError("ref missing")
    app.dependency_overrides[get_prompt_comparison_service] = lambda: mock_service

    resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/versions/compare",
        params={"base": "1", "target": "2"},
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND
    assert resp.json()["detail"] == "ref missing"
    mock_service.compare_versions.assert_awaited_once_with(
        project_id=SEED_PROJECT_ID,
        prompt_name="code-reviewer",
        base_ref="1",
        target_ref="2",
    )


def test_compare_enforces_auth_and_rbac(client, collab_headers):
    url = f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/versions/compare"
    params = {"base": "1", "target": "2"}

    # Missing token -> 401
    assert client.get(url, params=params).status_code == status.HTTP_401_UNAUTHORIZED

    # Project collaborator -> 200
    assert (
        client.get(url, params=params, headers=collab_headers).status_code
        == status.HTTP_200_OK
    )

    # Missing project -> 404
    assert (
        client.get(
            f"/projects/{uuid4()}/prompts/code-reviewer/versions/compare",
            params=params,
            headers=collab_headers,
        ).status_code
        == status.HTTP_404_NOT_FOUND
    )

    # Authenticated non-member -> 403
    client.post(
        "/auth/register",
        json={"email": "outsider-cmp@example.com", "password": "securepassword123"},
    )
    login_resp = client.post(
        "/auth/login",
        json={"email": "outsider-cmp@example.com", "password": "securepassword123"},
    )
    outsider_headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}
    assert (
        client.get(url, params=params, headers=outsider_headers).status_code
        == status.HTTP_403_FORBIDDEN
    )


@pytest.mark.parametrize("leading_zero", ["00", "01", "002"])
def test_compare_leading_zero_numeric_ref_returns_400(
    client, owner_headers, leading_zero
):
    resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/versions/compare",
        params={"base": leading_zero, "target": "2"},
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST


def test_version_endpoints_reject_page_and_version_overflow(client, owner_headers):
    over_page = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/versions",
        params={"page": MAX_PAGE_NUMBER + 1},
        headers=owner_headers,
    )
    assert over_page.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    over_version = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/versions/{PG_INTEGER_MAX + 1}",
        headers=owner_headers,
    )
    assert over_version.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    over_compare = client.get(
        f"/projects/{SEED_PROJECT_ID}/prompts/code-reviewer/versions/compare",
        params={"base": str(PG_INTEGER_MAX + 1), "target": "1"},
        headers=owner_headers,
    )
    assert over_compare.status_code == status.HTTP_400_BAD_REQUEST
