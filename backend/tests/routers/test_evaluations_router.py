from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import status

from app.core.dependencies import get_evaluation_service
from app.main import app
from app.models.constants import (
    MAX_EVAL_SCORE_MAGNITUDE,
    PG_BIGINT_MAX,
    PG_INTEGER_MAX,
)
from app.repositories.mock.evaluation_mock_repository import (
    SEED_EVALUATION_SCHEMA_ID,
    SEED_RUN_IDS,
)
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID
from app.repositories.mock.prompt_mock_repository import (
    SEED_REVIEWER_V2_ID,
    SEED_WELCOME_V1_ID,
)
from app.services.errors import BadRequestError, GoneError, NotFoundError

# --- Evaluation Schemas Endpoints ---


def test_evaluation_schema_crud_and_cursor_pagination(
    client, owner_headers, fresh_project_id
):
    base_url = f"/projects/{fresh_project_id}/evaluation-schemas"

    # 1. Create two schemas
    first_resp = client.post(
        base_url,
        json={
            "name": "  relevance  ",
            "fields": {"type": "object", "properties": {"score": {"type": "number"}}},
        },
        headers=owner_headers,
    )
    assert first_resp.status_code == status.HTTP_201_CREATED
    first = first_resp.json()
    assert first["name"] == "relevance"
    assert first["latest_version"] == 1

    second_resp = client.post(
        base_url,
        json={"name": "safety", "fields": {"type": "object"}},
        headers=owner_headers,
    )
    assert second_resp.status_code == status.HTTP_201_CREATED
    second = second_resp.json()

    # Duplicate name -> 409
    dup_resp = client.post(
        base_url,
        json={"name": "safety", "fields": {}},
        headers=owner_headers,
    )
    assert dup_resp.status_code == status.HTTP_409_CONFLICT

    # 2. Cursor pagination traverses both schemas cleanly without duplicates
    page1 = client.get(base_url, params={"limit": 1}, headers=owner_headers)
    assert page1.status_code == status.HTTP_200_OK
    page1_data = page1.json()
    assert len(page1_data["items"]) == 1
    assert page1_data["next_cursor"] is not None

    page2 = client.get(
        base_url,
        params={"limit": 1, "cursor": page1_data["next_cursor"]},
        headers=owner_headers,
    )
    assert page2.status_code == status.HTTP_200_OK
    page2_data = page2.json()
    assert len(page2_data["items"]) == 1
    assert page2_data["next_cursor"] is None
    assert {page1_data["items"][0]["id"], page2_data["items"][0]["id"]} == {
        first["id"],
        second["id"],
    }

    # 3. Get single schema
    get_resp = client.get(f"{base_url}/{first['id']}", headers=owner_headers)
    assert get_resp.status_code == status.HTTP_200_OK
    assert get_resp.json()["name"] == "relevance"

    # 4. Update schema (fields update increments latest_version)
    patch_resp = client.patch(
        f"{base_url}/{first['id']}",
        json={
            "name": "relevance-updated",
            "fields": {"type": "object", "properties": {"score": {"type": "integer"}}},
        },
        headers=owner_headers,
    )
    assert patch_resp.status_code == status.HTTP_200_OK
    assert patch_resp.json()["name"] == "relevance-updated"
    assert patch_resp.json()["latest_version"] == 2

    # 5. Archive schema -> excluded by default, visible with include_archived=true
    del_resp = client.delete(f"{base_url}/{first['id']}", headers=owner_headers)
    assert del_resp.status_code == status.HTTP_200_OK
    assert del_resp.json()["status"] == "archived"

    active_list = client.get(base_url, headers=owner_headers).json()["items"]
    assert [item["id"] for item in active_list] == [second["id"]]

    all_list = client.get(
        base_url, params={"include_archived": True}, headers=owner_headers
    ).json()["items"]
    assert len(all_list) == 2


@pytest.mark.parametrize(
    "bad_body",
    [
        {"name": "   ", "fields": {}},
        {"name": "valid"},
        {"fields": {}},
    ],
)
def test_create_schema_validation_errors_return_422(client, owner_headers, bad_body):
    resp = client.post(
        f"/projects/{SEED_PROJECT_ID}/evaluation-schemas",
        json=bad_body,
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_update_schema_empty_payload_returns_422(client, owner_headers):
    resp = client.patch(
        f"/projects/{SEED_PROJECT_ID}/evaluation-schemas/{SEED_EVALUATION_SCHEMA_ID}",
        json={},
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


# --- Runs & Payloads Endpoints ---


def test_runs_create_list_filter_get_and_payload(client, owner_headers):
    base_url = f"/projects/{SEED_PROJECT_ID}/runs"

    # 1. Seeded runs list newest-first with cursor pagination
    page1 = client.get(base_url, params={"limit": 2}, headers=owner_headers)
    assert page1.status_code == status.HTTP_200_OK
    p1 = page1.json()
    assert [r["id"] for r in p1["items"]] == [
        str(SEED_RUN_IDS[2]),
        str(SEED_RUN_IDS[1]),
    ]
    assert p1["next_cursor"] is not None

    page2 = client.get(
        base_url,
        params={"limit": 2, "cursor": p1["next_cursor"]},
        headers=owner_headers,
    )
    assert page2.status_code == status.HTTP_200_OK
    p2 = page2.json()
    assert [r["id"] for r in p2["items"]] == [str(SEED_RUN_IDS[0])]
    assert p2["next_cursor"] is None

    # 2. Filter by status & prompt_name
    filtered = client.get(
        base_url,
        params={"status": "success", "prompt_name": "welcome-email"},
        headers=owner_headers,
    )
    assert filtered.status_code == status.HTTP_200_OK
    assert [r["id"] for r in filtered.json()["items"]] == [str(SEED_RUN_IDS[0])]

    # 3. Create new run
    create_resp = client.post(
        base_url,
        json={
            "prompt_version_id": str(SEED_REVIEWER_V2_ID),
            "source": "playground",
            "status": "success",
            "model": "gpt-4.1",
            "latency_ms": 320,
            "input_tokens": 50,
            "output_tokens": 90,
            "cost_micros": 700,
            "evaluation_schema_id": str(SEED_EVALUATION_SCHEMA_ID),
            "eval_scores": {"accuracy": 0.88},
            "input_variables": {"diff": "a -> b"},
            "raw_output": {"summary": "ok"},
        },
        headers=owner_headers,
    )
    assert create_resp.status_code == status.HTTP_201_CREATED
    created = create_resp.json()
    assert created["evaluation_schema_version"] == 1
    assert "input_variables" not in created
    assert "raw_output" not in created

    # 4. Get slim run and separate payload
    get_resp = client.get(f"{base_url}/{created['id']}", headers=owner_headers)
    assert get_resp.status_code == status.HTTP_200_OK
    assert get_resp.json()["eval_scores"] == {"accuracy": 0.88}

    payload_resp = client.get(
        f"{base_url}/{created['id']}/payload", headers=owner_headers
    )
    assert payload_resp.status_code == status.HTTP_200_OK
    assert payload_resp.json()["input_variables"] == {"diff": "a -> b"}
    assert payload_resp.json()["raw_output"] == {"summary": "ok"}


@pytest.mark.parametrize(
    "bad_body",
    [
        # evaluation_schema_version without evaluation_schema_id
        {
            "prompt_version_id": str(SEED_WELCOME_V1_ID),
            "source": "sdk",
            "status": "success",
            "model": "gpt-4.1",
            "latency_ms": 10,
            "evaluation_schema_version": 1,
        },
        # Invalid enum values
        {
            "prompt_version_id": str(SEED_WELCOME_V1_ID),
            "source": "cli",
            "status": "success",
            "model": "gpt-4.1",
            "latency_ms": 10,
        },
        # Negative latency
        {
            "prompt_version_id": str(SEED_WELCOME_V1_ID),
            "source": "sdk",
            "status": "success",
            "model": "gpt-4.1",
            "latency_ms": -5,
        },
        # eval_scores without evaluation_schema_id
        {
            "prompt_version_id": str(SEED_WELCOME_V1_ID),
            "source": "sdk",
            "status": "success",
            "model": "gpt-4.1",
            "latency_ms": 10,
            "eval_scores": {"accuracy": 0.9},
        },
        # error_code set on success run
        {
            "prompt_version_id": str(SEED_WELCOME_V1_ID),
            "source": "sdk",
            "status": "success",
            "model": "gpt-4.1",
            "latency_ms": 10,
            "error_code": "TIMEOUT",
        },
        # blank eval_scores key
        {
            "prompt_version_id": str(SEED_WELCOME_V1_ID),
            "source": "sdk",
            "status": "success",
            "model": "gpt-4.1",
            "latency_ms": 10,
            "evaluation_schema_id": str(SEED_EVALUATION_SCHEMA_ID),
            "eval_scores": {"": 0.5},
        },
        # whitespace-only eval_scores key
        {
            "prompt_version_id": str(SEED_WELCOME_V1_ID),
            "source": "sdk",
            "status": "success",
            "model": "gpt-4.1",
            "latency_ms": 10,
            "evaluation_schema_id": str(SEED_EVALUATION_SCHEMA_ID),
            "eval_scores": {"   ": 0.5},
        },
        # PG integer overflows
        {
            "prompt_version_id": str(SEED_WELCOME_V1_ID),
            "source": "sdk",
            "status": "success",
            "model": "gpt-4.1",
            "latency_ms": PG_INTEGER_MAX + 1,
        },
        {
            "prompt_version_id": str(SEED_WELCOME_V1_ID),
            "source": "sdk",
            "status": "success",
            "model": "gpt-4.1",
            "latency_ms": 10,
            "input_tokens": PG_INTEGER_MAX + 1,
        },
        {
            "prompt_version_id": str(SEED_WELCOME_V1_ID),
            "source": "sdk",
            "status": "success",
            "model": "gpt-4.1",
            "latency_ms": 10,
            "output_tokens": PG_INTEGER_MAX + 1,
        },
        {
            "prompt_version_id": str(SEED_WELCOME_V1_ID),
            "source": "sdk",
            "status": "success",
            "model": "gpt-4.1",
            "latency_ms": 10,
            "evaluation_schema_id": str(SEED_EVALUATION_SCHEMA_ID),
            "evaluation_schema_version": PG_INTEGER_MAX + 1,
        },
        {
            "prompt_version_id": str(SEED_WELCOME_V1_ID),
            "source": "sdk",
            "status": "success",
            "model": "gpt-4.1",
            "latency_ms": 10,
            "cost_micros": PG_BIGINT_MAX + 1,
        },
        # Extreme eval_scores magnitude
        {
            "prompt_version_id": str(SEED_WELCOME_V1_ID),
            "source": "sdk",
            "status": "success",
            "model": "gpt-4.1",
            "latency_ms": 10,
            "evaluation_schema_id": str(SEED_EVALUATION_SCHEMA_ID),
            "eval_scores": {"score": MAX_EVAL_SCORE_MAGNITUDE * 10},
        },
    ],
)
def test_create_run_validation_errors_return_422(client, owner_headers, bad_body):
    resp = client.post(
        f"/projects/{SEED_PROJECT_ID}/runs",
        json=bad_body,
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_bad_cursor_returns_400(client, owner_headers):
    bad_schema_cursor = client.get(
        f"/projects/{SEED_PROJECT_ID}/evaluation-schemas",
        params={"cursor": "invalid-cursor!"},
        headers=owner_headers,
    )
    assert bad_schema_cursor.status_code == status.HTTP_400_BAD_REQUEST
    assert bad_schema_cursor.json() == {
        "detail": "Invalid pagination cursor.",
        "code": "BAD_REQUEST",
    }

    bad_run_cursor = client.get(
        f"/projects/{SEED_PROJECT_ID}/runs",
        params={"cursor": "invalid-cursor!"},
        headers=owner_headers,
    )
    assert bad_run_cursor.status_code == status.HTTP_400_BAD_REQUEST
    assert bad_run_cursor.json() == {
        "detail": "Invalid pagination cursor.",
        "code": "BAD_REQUEST",
    }


def test_router_maps_gone_bad_request_and_not_found_errors(client, owner_headers):
    mock_service = AsyncMock()
    mock_service.get_run_payload.side_effect = GoneError(
        "Payload expired", code="PAYLOAD_EXPIRED"
    )
    mock_service.list_runs.side_effect = BadRequestError("Malformed cursor")
    mock_service.get_schema.side_effect = NotFoundError("Schema missing")
    app.dependency_overrides[get_evaluation_service] = lambda: mock_service

    gone_resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/runs/{SEED_RUN_IDS[0]}/payload",
        headers=owner_headers,
    )
    assert gone_resp.status_code == status.HTTP_410_GONE
    assert gone_resp.json() == {
        "detail": "Payload expired",
        "code": "PAYLOAD_EXPIRED",
    }

    bad_req_resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/runs",
        headers=owner_headers,
    )
    assert bad_req_resp.status_code == status.HTTP_400_BAD_REQUEST
    assert bad_req_resp.json() == {
        "detail": "Malformed cursor",
        "code": "BAD_REQUEST",
    }

    not_found_resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/evaluation-schemas/{uuid4()}",
        headers=owner_headers,
    )
    assert not_found_resp.status_code == status.HTTP_404_NOT_FOUND
    assert not_found_resp.json() == {"detail": "Schema missing", "code": "NOT_FOUND"}


# --- RBAC Enforcement ---


def test_evaluation_routes_enforce_auth_and_rbac(client, collab_headers):
    schemas_url = f"/projects/{SEED_PROJECT_ID}/evaluation-schemas"
    runs_url = f"/projects/{SEED_PROJECT_ID}/runs"

    # Missing token -> 401
    assert client.get(schemas_url).status_code == status.HTTP_401_UNAUTHORIZED
    assert client.get(runs_url).status_code == status.HTTP_401_UNAUTHORIZED

    # Collaborator -> 200
    assert (
        client.get(schemas_url, headers=collab_headers).status_code
        == status.HTTP_200_OK
    )
    assert (
        client.get(runs_url, headers=collab_headers).status_code == status.HTTP_200_OK
    )

    # Missing project -> 404
    assert (
        client.get(f"/projects/{uuid4()}/runs", headers=collab_headers).status_code
        == status.HTTP_404_NOT_FOUND
    )

    # Authenticated non-member -> 403
    client.post(
        "/auth/register",
        json={"email": "outsider-eval@example.com", "password": "securepassword123"},
    )
    login_resp = client.post(
        "/auth/login",
        json={"email": "outsider-eval@example.com", "password": "securepassword123"},
    )
    outsider_headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}
    assert (
        client.get(schemas_url, headers=outsider_headers).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        client.get(runs_url, headers=outsider_headers).status_code
        == status.HTTP_403_FORBIDDEN
    )


def test_create_run_idempotency_key_and_schema_validation(client, owner_headers):
    schema_url = f"/projects/{SEED_PROJECT_ID}/evaluation-schemas"
    runs_url = f"/projects/{SEED_PROJECT_ID}/runs"

    # Unsafe / invalid schema definitions are rejected with INVALID_EVALUATION_SCHEMA
    bad_ref = client.post(
        schema_url,
        json={"name": "ssrf-schema", "fields": {"$ref": "http://127.0.0.1/x"}},
        headers=owner_headers,
    )
    assert bad_ref.status_code == status.HTTP_400_BAD_REQUEST
    assert bad_ref.json()["code"] == "INVALID_EVALUATION_SCHEMA"

    bad_pattern = client.post(
        schema_url,
        json={
            "name": "redos-schema",
            "fields": {"properties": {"note": {"type": "string", "pattern": "(a+)+$"}}},
        },
        headers=owner_headers,
    )
    assert bad_pattern.status_code == status.HTTP_400_BAD_REQUEST
    assert bad_pattern.json()["code"] == "INVALID_EVALUATION_SCHEMA"

    # Create strict evaluation schema
    created_schema = client.post(
        schema_url,
        json={
            "name": "strict-quality",
            "fields": {
                "type": "object",
                "required": ["accuracy"],
                "additionalProperties": False,
                "properties": {
                    "accuracy": {"type": "number", "minimum": 0, "maximum": 1}
                },
            },
        },
        headers=owner_headers,
    )
    assert created_schema.status_code == status.HTTP_201_CREATED
    schema_id = created_schema.json()["id"]

    # Invalid eval_scores rejected with INVALID_EVAL_SCORES
    invalid_run = client.post(
        runs_url,
        json={
            "prompt_version_id": str(SEED_WELCOME_V1_ID),
            "source": "sdk",
            "status": "success",
            "model": "gpt-4.1",
            "latency_ms": 50,
            "evaluation_schema_id": schema_id,
            "eval_scores": {"acuracy": "good"},
        },
        headers=owner_headers,
    )
    assert invalid_run.status_code == status.HTTP_400_BAD_REQUEST
    assert invalid_run.json()["code"] == "INVALID_EVAL_SCORES"

    # Blank / overly long / control-char Idempotency-Key rejected
    base_payload = {
        "prompt_version_id": str(SEED_WELCOME_V1_ID),
        "source": "sdk",
        "status": "success",
        "model": "gpt-4.1",
        "latency_ms": 50,
        "evaluation_schema_id": schema_id,
        "eval_scores": {"accuracy": 0.91},
    }
    for bad_key in ("   ", "a" * 129, "bad\tkey"):
        bad_resp = client.post(
            runs_url,
            json=base_payload,
            headers={**owner_headers, "Idempotency-Key": bad_key},
        )
        assert bad_resp.status_code == status.HTTP_400_BAD_REQUEST
        assert bad_resp.json()["code"] == "INVALID_IDEMPOTENCY_KEY"

    # First call -> 201 Created; replay (even after archiving schema) -> 200 OK
    first = client.post(
        runs_url,
        json=base_payload,
        headers={**owner_headers, "Idempotency-Key": "run-key-001"},
    )
    assert first.status_code == status.HTTP_201_CREATED
    assert "Idempotent-Replay" not in first.headers

    assert (
        client.delete(f"{schema_url}/{schema_id}", headers=owner_headers).status_code
        == status.HTTP_200_OK
    )

    replay = client.post(
        runs_url,
        json=base_payload,
        headers={**owner_headers, "Idempotency-Key": "run-key-001"},
    )
    assert replay.status_code == status.HTTP_200_OK
    assert replay.headers.get("Idempotent-Replay") == "true"
    assert replay.json()["id"] == first.json()["id"]

    # Reusing the same Idempotency-Key with a different payload -> 409 mismatch
    mismatch = client.post(
        runs_url,
        json={**base_payload, "latency_ms": 999},
        headers={**owner_headers, "Idempotency-Key": "run-key-001"},
    )
    assert mismatch.status_code == status.HTTP_409_CONFLICT
    assert mismatch.json()["code"] == "IDEMPOTENCY_KEY_PAYLOAD_MISMATCH"


def test_restore_evaluation_schema_lifecycle_and_rbac(
    client, owner_headers, collab_headers, fresh_project_id
):
    schema_url = (
        f"/projects/{SEED_PROJECT_ID}/evaluation-schemas/{SEED_EVALUATION_SCHEMA_ID}"
    )
    restore_url = f"{schema_url}/restore"
    runs_url = f"/projects/{SEED_PROJECT_ID}/runs"
    run_payload = {
        "prompt_version_id": str(SEED_WELCOME_V1_ID),
        "source": "sdk",
        "status": "success",
        "model": "gpt-4.1",
        "latency_ms": 100,
        "evaluation_schema_id": str(SEED_EVALUATION_SCHEMA_ID),
    }

    # 1. Archive schema -> PATCH and POST /runs both return 409
    assert client.delete(schema_url, headers=owner_headers).status_code == (
        status.HTTP_200_OK
    )
    assert (
        client.patch(
            schema_url, json={"name": "blocked"}, headers=owner_headers
        ).status_code
        == status.HTTP_409_CONFLICT
    )
    assert (
        client.post(runs_url, json=run_payload, headers=owner_headers).status_code
        == status.HTTP_409_CONFLICT
    )

    # 2. Missing auth -> 401; wrong project -> 404; unknown schema -> 404
    assert client.post(restore_url).status_code == status.HTTP_401_UNAUTHORIZED
    assert (
        client.post(
            f"/projects/{fresh_project_id}/evaluation-schemas/{SEED_EVALUATION_SCHEMA_ID}/restore",
            headers=owner_headers,
        ).status_code
        == status.HTTP_404_NOT_FOUND
    )
    assert (
        client.post(
            f"/projects/{SEED_PROJECT_ID}/evaluation-schemas/{uuid4()}/restore",
            headers=owner_headers,
        ).status_code
        == status.HTTP_404_NOT_FOUND
    )

    # 3. Collaborator restores schema -> 200 and visible in default list again
    restore_resp = client.post(restore_url, headers=collab_headers)
    assert restore_resp.status_code == status.HTTP_200_OK
    restored = restore_resp.json()
    assert restored["id"] == str(SEED_EVALUATION_SCHEMA_ID)
    assert restored["archived_at"] is None

    active_ids = [
        item["id"]
        for item in client.get(
            f"/projects/{SEED_PROJECT_ID}/evaluation-schemas", headers=owner_headers
        ).json()["items"]
    ]
    assert str(SEED_EVALUATION_SCHEMA_ID) in active_ids

    # 4. PATCH and POST /runs succeed again after restore
    assert (
        client.patch(
            schema_url, json={"name": "quality-review-restored"}, headers=owner_headers
        ).status_code
        == status.HTTP_200_OK
    )
    assert (
        client.post(runs_url, json=run_payload, headers=owner_headers).status_code
        == status.HTTP_201_CREATED
    )


@pytest.mark.parametrize(
    "params",
    [
        {"prompt_name": ""},
        {"prompt_name": "   "},
        {"prompt_version_id": ""},
        {"prompt_version_id": "\t\n"},
        {"model": ""},
        {"model": "   "},
        {"model": "gpt-4.1\x00"},
    ],
)
def test_list_runs_blank_or_nul_filters_return_422(client, owner_headers, params):
    resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/runs",
        params=params,
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_list_runs_strips_whitespace_in_query_filters(client, owner_headers):
    resp = client.get(
        f"/projects/{SEED_PROJECT_ID}/runs",
        params={
            "prompt_name": "  welcome-email  ",
            "prompt_version_id": str(SEED_WELCOME_V1_ID),
            "model": "  gpt-4.1  ",
            "status": "success",
        },
        headers=owner_headers,
    )
    assert resp.status_code == status.HTTP_200_OK
    assert [r["id"] for r in resp.json()["items"]] == [str(SEED_RUN_IDS[0])]
