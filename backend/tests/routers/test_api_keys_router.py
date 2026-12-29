from uuid import uuid4

from fastapi import status

from app.repositories.mock.auth_mock_repository import SEED_OWNER_ID
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID
from app.repositories.mock.prompt_mock_repository import SEED_WELCOME_V1_ID


def test_owner_manages_api_keys_and_collaborator_is_forbidden(
    client, owner_headers, collab_headers
):
    url = f"/projects/{SEED_PROJECT_ID}/api-keys"

    # Collaborator cannot create, list, or revoke API keys
    assert (
        client.post(
            url, json={"name": "collab-key"}, headers=collab_headers
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        client.get(url, headers=collab_headers).status_code == status.HTTP_403_FORBIDDEN
    )

    created = client.post(url, json={"name": "prod-sdk"}, headers=owner_headers)
    assert created.status_code == status.HTTP_201_CREATED
    body = created.json()
    assert body["name"] == "prod-sdk"
    assert body["project_id"] == str(SEED_PROJECT_ID)
    assert body["created_by"] == str(SEED_OWNER_ID)
    assert body["raw_key"].startswith("pck_key_")
    assert body["key_prefix"] == body["raw_key"][:12]
    assert "key_hash" not in body

    # Duplicate active name -> 409 API_KEY_ALREADY_EXISTS
    dup = client.post(url, json={"name": "prod-sdk"}, headers=owner_headers)
    assert dup.status_code == status.HTTP_409_CONFLICT
    assert dup.json()["code"] == "API_KEY_ALREADY_EXISTS"

    # List hides raw_key and key_hash
    listed = client.get(url, headers=owner_headers)
    assert listed.status_code == status.HTTP_200_OK
    items = listed.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == body["id"]
    assert "raw_key" not in items[0]
    assert "key_hash" not in items[0]

    # Revoke succeeds and hides key by default
    revoked = client.delete(f"{url}/{body['id']}", headers=owner_headers)
    assert revoked.status_code == status.HTTP_200_OK
    assert revoked.json()["status"] == "revoked"
    assert client.get(url, headers=owner_headers).json()["items"] == []
    assert (
        len(
            client.get(f"{url}?include_revoked=true", headers=owner_headers).json()[
                "items"
            ]
        )
        == 1
    )

    # Revoked key cannot authenticate
    key_headers = {"Authorization": f"Bearer {body['raw_key']}"}
    assert (
        client.get(
            f"/projects/{SEED_PROJECT_ID}/prompts", headers=key_headers
        ).status_code
        == status.HTTP_401_UNAUTHORIZED
    )


def test_run_attribution_uses_verified_context_and_ignores_spoofed_api_key_id(
    client, owner_headers, fresh_project_id
):
    key_resp = client.post(
        f"/projects/{SEED_PROJECT_ID}/api-keys",
        json={"name": "sdk-writer"},
        headers=owner_headers,
    )
    assert key_resp.status_code == status.HTTP_201_CREATED
    api_key_id = key_resp.json()["id"]
    api_key_headers = {"Authorization": f"Bearer {key_resp.json()['raw_key']}"}

    fake_api_key_id = str(uuid4())
    runs_url = f"/projects/{SEED_PROJECT_ID}/runs"
    payload = {
        "prompt_version_id": str(SEED_WELCOME_V1_ID),
        "source": "sdk",
        "status": "success",
        "model": "gpt-4.1",
        "latency_ms": 120,
        "api_key_id": fake_api_key_id,
    }

    # User session sets user_id and ignores spoofed api_key_id
    user_run = client.post(runs_url, json=payload, headers=owner_headers)
    assert user_run.status_code == status.HTTP_201_CREATED
    assert user_run.json()["user_id"] == str(SEED_OWNER_ID)
    assert user_run.json()["api_key_id"] is None

    # API key sets api_key_id and ignores spoofed api_key_id
    key_run = client.post(runs_url, json=payload, headers=api_key_headers)
    assert key_run.status_code == status.HTTP_201_CREATED
    assert key_run.json()["api_key_id"] == api_key_id
    assert key_run.json()["user_id"] is None

    # API key cannot act on a different project
    cross_project = client.get(
        f"/projects/{fresh_project_id}/prompts", headers=api_key_headers
    )
    assert cross_project.status_code == status.HTTP_403_FORBIDDEN
    assert cross_project.json()["code"] == "API_KEY_PROJECT_MISMATCH"

    # Deleting a project immediately invalidates its API keys
    deleted_key = client.post(
        f"/projects/{fresh_project_id}/api-keys",
        json={"name": "ephemeral-key"},
        headers=owner_headers,
    )
    assert deleted_key.status_code == status.HTTP_201_CREATED
    ephemeral_headers = {"Authorization": f"Bearer {deleted_key.json()['raw_key']}"}
    assert (
        client.get(
            f"/projects/{fresh_project_id}/prompts", headers=ephemeral_headers
        ).status_code
        == status.HTTP_200_OK
    )
    assert (
        client.delete(
            f"/projects/{fresh_project_id}", headers=owner_headers
        ).status_code
        == status.HTTP_200_OK
    )
    assert (
        client.get(
            f"/projects/{fresh_project_id}/prompts", headers=ephemeral_headers
        ).status_code
        == status.HTTP_401_UNAUTHORIZED
    )
