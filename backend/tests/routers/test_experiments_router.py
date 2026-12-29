from app.repositories.mock.experiment_mock_repository import SEED_EXPERIMENT_ID
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID
from app.repositories.mock.prompt_mock_repository import (
    SEED_REVIEWER_V1_ID,
    SEED_REVIEWER_V2_ID,
)


def test_experiment_read_list_resolve_and_metrics_routes(client, collab_headers):
    base = f"/projects/{SEED_PROJECT_ID}/experiments"
    listed = client.get(base, headers=collab_headers)
    assert listed.status_code == 200
    assert "items" in listed.json()
    assert any(item["id"] == str(SEED_EXPERIMENT_ID) for item in listed.json()["items"])

    response = client.get(f"{base}/{SEED_EXPERIMENT_ID}", headers=collab_headers)
    assert response.status_code == 200
    assert response.json()["status"] == "running"

    resolved = client.post(
        f"{base}/{SEED_EXPERIMENT_ID}/resolve",
        headers=collab_headers,
        json={"assignment_key": "customer-123"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["experiment_id"] == str(SEED_EXPERIMENT_ID)
    assert resolved.json()["prompt_version_id"] in {
        str(SEED_REVIEWER_V1_ID),
        str(SEED_REVIEWER_V2_ID),
    }

    metrics = client.get(f"{base}/{SEED_EXPERIMENT_ID}/metrics", headers=collab_headers)
    assert metrics.status_code == 200
    assert len(metrics.json()["variants"]) == 2


def test_experiment_create_duplicate_lifecycle_and_paused_fallback_route(
    client, collab_headers
):
    base = f"/projects/{SEED_PROJECT_ID}/experiments"
    payload = {
        "name": "router-experiment",
        "prompt_name": "code-reviewer",
        "variants": [
            {
                "prompt_version_id": str(SEED_REVIEWER_V1_ID),
                "key": "control",
                "traffic_weight": 50,
            },
            {
                "prompt_version_id": str(SEED_REVIEWER_V2_ID),
                "key": "treatment",
                "traffic_weight": 50,
            },
        ],
        "fallback_type": "version",
        "fallback_version_id": str(SEED_REVIEWER_V1_ID),
    }
    created = client.post(base, headers=collab_headers, json=payload)
    assert created.status_code == 201
    experiment_id = created.json()["id"]
    assert created.json()["status"] == "draft"

    duplicate = client.post(base, headers=collab_headers, json=payload)
    assert duplicate.status_code == 409

    running = client.patch(
        f"{base}/{experiment_id}/status",
        headers=collab_headers,
        json={"status": "running"},
    )
    assert running.status_code == 200

    paused = client.patch(
        f"{base}/{experiment_id}/status",
        headers=collab_headers,
        json={"status": "paused"},
    )
    assert paused.status_code == 200

    resolved = client.post(
        f"{base}/{experiment_id}/resolve",
        headers=collab_headers,
        json={"assignment_key": "customer-123"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["is_fallback"] is True
    assert resolved.json()["experiment_id"] is None


def test_list_experiments_supports_cursor_pagination(client, collab_headers):
    base = f"/projects/{SEED_PROJECT_ID}/experiments"
    for name in ("paged-exp-a", "paged-exp-b"):
        resp = client.post(
            base,
            headers=collab_headers,
            json={
                "name": name,
                "prompt_name": "code-reviewer",
                "variants": [
                    {
                        "prompt_version_id": str(SEED_REVIEWER_V1_ID),
                        "key": "control",
                        "traffic_weight": 50,
                    },
                    {
                        "prompt_version_id": str(SEED_REVIEWER_V2_ID),
                        "key": "treatment",
                        "traffic_weight": 50,
                    },
                ],
                "fallback_type": "version",
                "fallback_version_id": str(SEED_REVIEWER_V1_ID),
            },
        )
        assert resp.status_code == 201

    p1 = client.get(base, params={"limit": 2}, headers=collab_headers)
    assert p1.status_code == 200
    assert len(p1.json()["items"]) == 2
    assert p1.json()["next_cursor"] is not None

    p2 = client.get(
        base,
        params={"limit": 2, "cursor": p1.json()["next_cursor"]},
        headers=collab_headers,
    )
    assert p2.status_code == 200
    assert len(p2.json()["items"]) == 1
    assert p2.json()["next_cursor"] is None

    bad = client.get(base, params={"cursor": "bad-cursor"}, headers=collab_headers)
    assert bad.status_code == 400
    assert bad.json()["code"] == "BAD_REQUEST"
