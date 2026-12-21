import pytest
from fastapi import status
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.models.constants import (
    MAX_CONFIG_BYTES,
    MAX_JSON_DEPTH,
    MAX_TEMPLATE_LENGTH,
)
from app.repositories.mock.evaluation_mock_repository import SEED_EVALUATION_SCHEMA_ID
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID
from app.repositories.mock.prompt_mock_repository import SEED_WELCOME_V1_ID
from app.schemas.hygiene import reject_nul_bytes, validate_json_value


def _nested_dict(depth: int) -> dict:
    current: dict = {"leaf": "ok"}
    for _ in range(depth):
        current = {"child": current}
    return current


def test_hygiene_rejects_nul_bytes_and_non_finite_floats_in_nested_structures():
    with pytest.raises(ValueError, match="NUL"):
        reject_nul_bytes("hello\x00world", "Template")

    with pytest.raises(ValueError, match="NUL"):
        validate_json_value(
            {"outer": [{"inner": "bad\x00value"}]},
            field_name="Config",
            max_bytes=1024,
        )

    with pytest.raises(ValueError, match="NUL"):
        validate_json_value(
            {"bad\x00key": 1},
            field_name="Config",
            max_bytes=1024,
        )

    for non_finite in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="NaN or Infinity"):
            validate_json_value(
                {"metrics": [1.0, {"val": non_finite}]},
                field_name="Config",
                max_bytes=1024,
            )


def test_hygiene_rejects_excessive_nesting_depth_iteratively():
    deep_payload = _nested_dict(1500)  # Above Python's recursion limit
    with pytest.raises(ValueError, match="nesting depth"):
        validate_json_value(
            deep_payload,
            field_name="Config",
            max_bytes=1_000_000,
            max_depth=MAX_JSON_DEPTH,
        )


def test_http_endpoints_reject_nul_nan_and_oversized_fields_with_422(
    client, owner_headers
):
    prompts_url = f"/projects/{SEED_PROJECT_ID}/prompts"
    runs_url = f"/projects/{SEED_PROJECT_ID}/runs"

    # NUL byte in template
    resp_nul = client.post(
        prompts_url,
        json={"name": "nul-test", "template": "hello\x00world"},
        headers=owner_headers,
    )
    assert resp_nul.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    # Oversized template
    resp_big_tpl = client.post(
        prompts_url,
        json={"name": "big-tpl", "template": "a" * (MAX_TEMPLATE_LENGTH + 1)},
        headers=owner_headers,
    )
    assert resp_big_tpl.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    # Oversized config dict
    resp_big_cfg = client.post(
        prompts_url,
        json={
            "name": "big-cfg",
            "template": "hi",
            "config": {"blob": "x" * MAX_CONFIG_BYTES},
        },
        headers=owner_headers,
    )
    assert resp_big_cfg.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    # Non-standard JSON NaN / Infinity in HTTP body
    for token in (b"NaN", b"Infinity", b"-Infinity"):
        raw = (
            b'{"name": "nan-test", "template": "hi", "config": {"temp": '
            + token
            + b"}}"
        )
        resp_nan = client.post(
            prompts_url,
            content=raw,
            headers={**owner_headers, "Content-Type": "application/json"},
        )
        assert resp_nan.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    # Nested NUL in run input_variables
    resp_run_nul = client.post(
        runs_url,
        json={
            "prompt_version_id": str(SEED_WELCOME_V1_ID),
            "source": "sdk",
            "status": "success",
            "model": "gpt-4.1",
            "latency_ms": 10,
            "evaluation_schema_id": str(SEED_EVALUATION_SCHEMA_ID),
            "input_variables": {"nested": {"text": "abc\x00def"}},
        },
        headers=owner_headers,
    )
    assert resp_run_nul.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_body_size_middleware_rejects_oversized_content_length_and_streaming():
    small_app = create_app(
        Settings(
            max_request_body_bytes=64,
            cors_origins=["https://app.example.com"],
        )
    )
    with TestClient(small_app) as test_client:
        # 1. Rejected via Content-Length with CORS header preserved
        resp_cl = test_client.post(
            "/auth/login",
            json={"email": "owner@pucket.dev", "password": "x" * 100},
            headers={"Origin": "https://app.example.com"},
        )
        assert resp_cl.status_code == status.HTTP_413_CONTENT_TOO_LARGE
        assert (
            resp_cl.headers["access-control-allow-origin"] == "https://app.example.com"
        )

        # 2. Rejected via chunked streaming (no Content-Length)
        def _chunks():
            for _ in range(5):
                yield b"a" * 20

        resp_stream = test_client.post(
            "/auth/login",
            content=_chunks(),
            headers={"Content-Type": "application/json"},
        )
        assert resp_stream.status_code == status.HTTP_413_CONTENT_TOO_LARGE
