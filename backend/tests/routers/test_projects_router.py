from uuid import uuid4

from fastapi import status

from app.repositories.mock.auth_mock_repository import SEED_COLLAB_ID, SEED_OWNER_ID
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID

import pytest


def _auth_header(client, email: str, password: str = "password123") -> dict[str, str]:
    resp = client.post("/auth/login", json={"email": email, "password": password})
    assert resp.status_code == status.HTTP_200_OK
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _register_and_login(
    client,
    email: str,
    password: str = "securepassword123",
    full_name: str = "Test User",
) -> tuple[str, dict[str, str]]:
    reg = client.post(
        "/auth/register",
        json={"email": email, "password": password, "full_name": full_name},
    )
    assert reg.status_code == status.HTTP_201_CREATED
    user_id = reg.json()["id"]
    return user_id, _auth_header(client, email, password)


# --- Authentication Guard ---


def test_projects_endpoints_require_bearer_token(client):
    assert (
        client.post("/projects", json={"name": "No Auth"}).status_code
        == status.HTTP_401_UNAUTHORIZED
    )
    assert client.get("/projects").status_code == status.HTTP_401_UNAUTHORIZED
    assert (
        client.get(f"/projects/{SEED_PROJECT_ID}").status_code
        == status.HTTP_401_UNAUTHORIZED
    )
    assert (
        client.get(f"/projects/{SEED_PROJECT_ID}/members").status_code
        == status.HTTP_401_UNAUTHORIZED
    )


# --- Create & List Projects ---


def test_create_and_list_my_projects(client):
    user_id, headers = _register_and_login(
        client, "alice@example.com", full_name="Alice"
    )

    # New user starts with no projects
    empty_resp = client.get("/projects", headers=headers)
    assert empty_resp.status_code == status.HTTP_200_OK
    assert empty_resp.json() == {"items": [], "next_cursor": None}

    # Create project -> creator becomes owner
    create_resp = client.post(
        "/projects",
        json={"name": "  Support Bot  ", "description": "Handles tickets"},
        headers=headers,
    )
    assert create_resp.status_code == status.HTTP_201_CREATED
    project = create_resp.json()
    assert project["name"] == "Support Bot"
    assert project["description"] == "Handles tickets"
    assert project["owner_id"] == user_id
    assert project["role"] == "owner"

    list_resp = client.get("/projects", headers=headers)
    assert list_resp.status_code == status.HTTP_200_OK
    assert len(list_resp.json()["items"]) == 1
    assert list_resp.json()["items"][0]["id"] == project["id"]


def test_create_project_blank_name_returns_422(client):
    headers = _auth_header(client, "owner@pucket.dev")
    resp = client.post("/projects", json={"name": "   "}, headers=headers)
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


# --- Read, Update, Delete & RBAC ---


def test_seeded_project_access_by_role(client):
    owner_headers = _auth_header(client, "owner@pucket.dev")
    collab_headers = _auth_header(client, "collab@pucket.dev")
    _, outsider_headers = _register_and_login(client, "outsider@example.com")

    # Owner and collaborator can view project
    owner_resp = client.get(f"/projects/{SEED_PROJECT_ID}", headers=owner_headers)
    assert owner_resp.status_code == status.HTTP_200_OK
    assert owner_resp.json()["role"] == "owner"

    collab_resp = client.get(f"/projects/{SEED_PROJECT_ID}", headers=collab_headers)
    assert collab_resp.status_code == status.HTTP_200_OK
    assert collab_resp.json()["role"] == "collaborator"

    # Non-member gets 403
    outsider_resp = client.get(f"/projects/{SEED_PROJECT_ID}", headers=outsider_headers)
    assert outsider_resp.status_code == status.HTTP_403_FORBIDDEN

    # Missing project gets 404; non-UUID project_id gets 422
    missing_resp = client.get(f"/projects/{uuid4()}", headers=owner_headers)
    assert missing_resp.status_code == status.HTTP_404_NOT_FOUND
    invalid_resp = client.get("/projects/does-not-exist", headers=owner_headers)
    assert invalid_resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_update_and_delete_project_owner_only(client):
    owner_headers = _auth_header(client, "owner@pucket.dev")
    collab_headers = _auth_header(client, "collab@pucket.dev")

    # Collaborator cannot update or delete
    assert (
        client.patch(
            f"/projects/{SEED_PROJECT_ID}",
            json={"name": "Hacked"},
            headers=collab_headers,
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        client.delete(
            f"/projects/{SEED_PROJECT_ID}", headers=collab_headers
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )

    # Owner can update
    patch_resp = client.patch(
        f"/projects/{SEED_PROJECT_ID}",
        json={"name": "Pucket Renamed", "description": "Updated desc"},
        headers=owner_headers,
    )
    assert patch_resp.status_code == status.HTTP_200_OK
    assert patch_resp.json()["name"] == "Pucket Renamed"
    assert patch_resp.json()["description"] == "Updated desc"

    # Owner can delete
    del_resp = client.delete(f"/projects/{SEED_PROJECT_ID}", headers=owner_headers)
    assert del_resp.status_code == status.HTTP_200_OK
    assert del_resp.json() == {"status": "deleted", "project_id": str(SEED_PROJECT_ID)}

    assert (
        client.get(f"/projects/{SEED_PROJECT_ID}", headers=owner_headers).status_code
        == status.HTTP_404_NOT_FOUND
    )


# --- Project Members (Collaborators) ---


def test_manage_project_members_lifecycle_and_rbac(client):
    owner_headers = _auth_header(client, "owner@pucket.dev")
    collab_headers = _auth_header(client, "collab@pucket.dev")
    new_user_id, new_user_headers = _register_and_login(
        client, "dev@example.com", full_name="New Dev"
    )

    # Both owner and collaborator can list members
    list_resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/members", headers=collab_headers
    )
    assert list_resp.status_code == status.HTTP_200_OK
    assert len(list_resp.json()["items"]) == 2

    # Collaborator cannot add or remove members
    assert (
        client.post(
            f"/projects/{SEED_PROJECT_ID}/members",
            json={"email": "dev@example.com"},
            headers=collab_headers,
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        client.delete(
            f"/projects/{SEED_PROJECT_ID}/members/{SEED_COLLAB_ID}",
            headers=collab_headers,
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )

    # Owner adds new collaborator
    add_resp = client.post(
        f"/projects/{SEED_PROJECT_ID}/members",
        json={"email": "  DEV@example.com "},
        headers=owner_headers,
    )
    assert add_resp.status_code == status.HTTP_201_CREATED
    assert add_resp.json()["user_id"] == new_user_id
    assert add_resp.json()["role"] == "collaborator"

    # Duplicate member -> 409; unknown email -> 404
    assert (
        client.post(
            f"/projects/{SEED_PROJECT_ID}/members",
            json={"email": "dev@example.com"},
            headers=owner_headers,
        ).status_code
        == status.HTTP_409_CONFLICT
    )
    assert (
        client.post(
            f"/projects/{SEED_PROJECT_ID}/members",
            json={"email": "ghost@example.com"},
            headers=owner_headers,
        ).status_code
        == status.HTTP_404_NOT_FOUND
    )

    # New collaborator can now access the project
    assert (
        client.get(f"/projects/{SEED_PROJECT_ID}", headers=new_user_headers).status_code
        == status.HTTP_200_OK
    )

    # Owner cannot remove themselves
    assert (
        client.delete(
            f"/projects/{SEED_PROJECT_ID}/members/{SEED_OWNER_ID}",
            headers=owner_headers,
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )

    # Owner removes collaborator -> loses access
    remove_resp = client.delete(
        f"/projects/{SEED_PROJECT_ID}/members/{new_user_id}",
        headers=owner_headers,
    )
    assert remove_resp.status_code == status.HTTP_200_OK
    assert remove_resp.json() == {"status": "removed", "user_id": new_user_id}

    assert (
        client.get(f"/projects/{SEED_PROJECT_ID}", headers=new_user_headers).status_code
        == status.HTTP_403_FORBIDDEN
    )


@pytest.mark.parametrize(
    "bad_payload",
    [
        {},
        {"name": None},
        {"name": None, "description": "Valid description"},
        {"name": "   "},
    ],
)
def test_update_project_invalid_patch_payload_returns_422(client, bad_payload):
    owner_headers = _auth_header(client, "owner@pucket.dev")
    resp = client.patch(
        f"/projects/{SEED_PROJECT_ID}",
        json=bad_payload,
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_update_project_can_clear_description_and_preserve_omitted_fields(client):
    owner_headers = _auth_header(client, "owner@pucket.dev")

    # Name-only patch keeps existing description
    name_only = client.patch(
        f"/projects/{SEED_PROJECT_ID}",
        json={"name": "Pucket Updated"},
        headers=owner_headers,
    )
    assert name_only.status_code == status.HTTP_200_OK
    assert name_only.json()["name"] == "Pucket Updated"
    assert name_only.json()["description"] == "Default seeded project"

    # Explicit null clears description without touching name
    clear_desc = client.patch(
        f"/projects/{SEED_PROJECT_ID}",
        json={"description": None},
        headers=owner_headers,
    )
    assert clear_desc.status_code == status.HTTP_200_OK
    assert clear_desc.json()["name"] == "Pucket Updated"
    assert clear_desc.json()["description"] is None


def test_list_projects_and_members_support_cursor_pagination(client):
    _, headers = _register_and_login(client, "pager@example.com")
    created_ids = []
    for idx in range(3):
        resp = client.post(
            "/projects", json={"name": f"Project {idx}"}, headers=headers
        )
        assert resp.status_code == status.HTTP_201_CREATED
        created_ids.append(resp.json()["id"])

    page1 = client.get("/projects", params={"limit": 2}, headers=headers)
    assert page1.status_code == status.HTTP_200_OK
    p1 = page1.json()
    assert len(p1["items"]) == 2
    assert p1["next_cursor"] is not None

    page2 = client.get(
        "/projects",
        params={"limit": 2, "cursor": p1["next_cursor"]},
        headers=headers,
    )
    assert page2.status_code == status.HTTP_200_OK
    p2 = page2.json()
    assert len(p2["items"]) == 1
    assert p2["next_cursor"] is None
    assert [i["id"] for i in p1["items"] + p2["items"]] == created_ids

    # Bad cursor returns 400 with BAD_REQUEST code
    bad_cursor = client.get(
        "/projects", params={"cursor": "not-a-cursor!"}, headers=headers
    )
    assert bad_cursor.status_code == status.HTTP_400_BAD_REQUEST
    assert bad_cursor.json()["code"] == "BAD_REQUEST"

    # Members cursor pagination on seeded project (2 seeded members)
    owner_headers = _auth_header(client, "owner@pucket.dev")
    m1 = client.get(
        f"/projects/{SEED_PROJECT_ID}/members",
        params={"limit": 1},
        headers=owner_headers,
    )
    assert m1.status_code == status.HTTP_200_OK
    assert len(m1.json()["items"]) == 1
    assert m1.json()["next_cursor"] is not None

    m2 = client.get(
        f"/projects/{SEED_PROJECT_ID}/members",
        params={"limit": 1, "cursor": m1.json()["next_cursor"]},
        headers=owner_headers,
    )
    assert m2.status_code == status.HTTP_200_OK
    assert len(m2.json()["items"]) == 1
    assert m2.json()["next_cursor"] is None
    assert {m1.json()["items"][0]["user_id"], m2.json()["items"][0]["user_id"]} == {
        str(SEED_OWNER_ID),
        str(SEED_COLLAB_ID),
    }
