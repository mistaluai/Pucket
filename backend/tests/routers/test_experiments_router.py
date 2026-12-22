from app.repositories.mock.experiment_mock_repository import SEED_EXPERIMENT_ID
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID
from app.repositories.mock.prompt_mock_repository import (
    SEED_REVIEWER_V1_ID,
    SEED_REVIEWER_V2_ID,
)


def test_experiment_read_resolve_and_metrics_routes(client, collab_headers):
    base = f"/projects/{SEED_PROJECT_ID}/experiments"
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


def test_experiment_create_lifecycle_and_paused_fallback_route(client, collab_headers):
    base = f"/projects/{SEED_PROJECT_ID}/experiments"
    created = client.post(
        base,
        headers=collab_headers,
        json={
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
        },
    )
    assert created.status_code == 201
    experiment_id = created.json()["id"]
    assert created.json()["status"] == "draft"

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
