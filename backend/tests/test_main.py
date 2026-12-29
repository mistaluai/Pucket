import logging

from fastapi import status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app, create_app
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID


def test_health_endpoint_returns_ok(client):
    response = client.get("/health")

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {"status": "ok"}


def test_lifespan_tracks_startup_and_shutdown():
    test_app = create_app()
    assert not getattr(test_app.state, "started", False)

    with TestClient(test_app) as test_client:
        assert test_app.state.started is True
        response = test_client.get("/health")
        assert response.status_code == status.HTTP_200_OK

    assert getattr(test_app.state, "started") is False


def test_cors_middleware_registered_on_app():
    assert any(middleware.cls is CORSMiddleware for middleware in app.user_middleware)


def test_cors_default_allows_origin_and_preflight(client):
    response = client.get("/health", headers={"Origin": "http://localhost:3000"})
    assert response.status_code == status.HTTP_200_OK
    assert response.headers["access-control-allow-origin"] == "*"
    assert "access-control-allow-credentials" not in response.headers
    expose_headers = response.headers.get("access-control-expose-headers", "").lower()
    assert "x-request-id" in expose_headers
    assert "idempotent-replay" in expose_headers

    preflight = client.options(
        "/health",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization, Content-Type",
        },
    )
    assert preflight.status_code == status.HTTP_200_OK
    assert preflight.headers["access-control-allow-origin"] == "*"
    assert "POST" in preflight.headers["access-control-allow-methods"]
    assert "authorization" in preflight.headers["access-control-allow-headers"].lower()


def test_cors_explicit_origins_from_env(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000, https://app.example.com")
    configured_app = create_app()

    with TestClient(configured_app) as test_client:
        allowed = test_client.get(
            "/health", headers={"Origin": "https://app.example.com"}
        )
        assert allowed.status_code == status.HTTP_200_OK
        assert (
            allowed.headers["access-control-allow-origin"] == "https://app.example.com"
        )
        assert allowed.headers["access-control-allow-credentials"] == "true"

        disallowed = test_client.get(
            "/health", headers={"Origin": "https://evil.example.com"}
        )
        assert disallowed.status_code == status.HTTP_200_OK
        assert "access-control-allow-origin" not in disallowed.headers


def test_create_app_uses_injected_settings():
    custom_settings = Settings(
        app_name="Custom Prompt Service",
        debug=True,
        cors_origins=["https://custom.example.com"],
    )
    configured_app = create_app(custom_settings)

    assert configured_app.title == "Custom Prompt Service"
    assert configured_app.debug is True
    assert configured_app.state.settings is custom_settings

    with TestClient(configured_app) as test_client:
        response = test_client.get(
            "/health", headers={"Origin": "https://custom.example.com"}
        )
        assert response.status_code == status.HTTP_200_OK
        assert (
            response.headers["access-control-allow-origin"]
            == "https://custom.example.com"
        )
        assert response.headers["access-control-allow-credentials"] == "true"


def test_unhandled_exception_returns_safe_500_and_logs_error(caplog):
    test_app = create_app()
    request_id = "req-500-trace-id"

    @test_app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("secret-db-connection-string")

    with caplog.at_level(logging.ERROR, logger="app.main"):
        with TestClient(test_app, raise_server_exceptions=False) as test_client:
            response = test_client.get("/boom", headers={"X-Request-ID": request_id})

    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert response.json() == {
        "detail": "Internal server error",
        "code": "INTERNAL_ERROR",
    }
    assert response.headers.get("x-request-id") == request_id
    assert "secret-db-connection-string" not in response.text
    error_records = [
        record
        for record in caplog.records
        if "Unhandled error on GET /boom" in record.getMessage()
    ]
    assert error_records
    assert error_records[-1].request_id == request_id


def test_access_denied_logs_warning_without_leaking_token(
    client, collab_headers, caplog
):
    raw_token = "super-secret-invalid-token"

    with caplog.at_level(logging.WARNING, logger="app.main"):
        unauth = client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {raw_token}"},
        )
        forbidden = client.delete(
            f"/projects/{SEED_PROJECT_ID}",
            headers=collab_headers,
        )

    assert unauth.status_code == status.HTTP_401_UNAUTHORIZED
    assert forbidden.status_code == status.HTTP_403_FORBIDDEN

    messages = [record.getMessage() for record in caplog.records]
    assert any("Access denied (401) on GET /auth/me" in msg for msg in messages)
    assert any(
        f"Access denied (403) on DELETE /projects/{SEED_PROJECT_ID}" in msg
        for msg in messages
    )
    assert all(raw_token not in msg for msg in messages)


def test_readiness_endpoint_returns_200_when_database_is_healthy():
    class _FakeConnection:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def execute(self, _stmt):
            return None

    class _FakeEngine:
        def connect(self):
            return _FakeConnection()

    test_app = create_app()
    with TestClient(test_app) as test_client:
        real_engine = test_app.state.db_engine
        test_app.state.db_engine = _FakeEngine()
        try:
            response = test_client.get("/health/ready")
        finally:
            test_app.state.db_engine = real_engine

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {"status": "alive", "api": "ok", "database": "ok"}


def test_readiness_endpoint_returns_503_when_database_fails():
    class _FailingEngine:
        def connect(self):
            raise RuntimeError("db down")

    test_app = create_app()
    with TestClient(test_app) as test_client:
        real_engine = test_app.state.db_engine
        test_app.state.db_engine = _FailingEngine()
        try:
            response = test_client.get("/health/ready")
        finally:
            test_app.state.db_engine = real_engine

    assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
    assert response.json() == {
        "status": "unavailable",
        "api": "ok",
        "database": "unavailable",
    }
