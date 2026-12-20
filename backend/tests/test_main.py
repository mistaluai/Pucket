from fastapi import status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app, create_app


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
