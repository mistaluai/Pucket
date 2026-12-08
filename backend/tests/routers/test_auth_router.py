from unittest.mock import AsyncMock

import pytest
from fastapi import status

from main import app
from routers.auth import get_auth_service
from services.errors import ConflictError, UnauthorizedError
from services.mock.auth_mock import _TOKENS, _USERS_BY_EMAIL


@pytest.fixture(autouse=True)
def reset_auth_state():
    """Clear in-memory auth stores and dependency overrides between tests."""
    _USERS_BY_EMAIL.clear()
    _TOKENS.clear()
    yield
    _USERS_BY_EMAIL.clear()
    _TOKENS.clear()
    app.dependency_overrides.clear()


# --- POST /auth/register ---


def test_register_success(client):
    payload = {
        "email": "  Ziad@Example.com ",
        "password": "securepassword123",
        "full_name": "  Ziad Nasser ",
    }

    response = client.post("/auth/register", json=payload)

    assert response.status_code == status.HTTP_201_CREATED
    data = response.json()
    assert data["id"]
    assert data["email"] == "ziad@example.com"
    assert data["full_name"] == "Ziad Nasser"
    assert data["created_at"]
    assert "password" not in data


def test_register_optional_full_name_defaults_to_none(client):
    payload = {
        "email": "user@example.com",
        "password": "securepassword123",
        "full_name": "   ",
    }

    response = client.post("/auth/register", json=payload)

    assert response.status_code == status.HTTP_201_CREATED
    assert response.json()["full_name"] is None


def test_register_duplicate_email_returns_409(client):
    payload = {
        "email": "dup@example.com",
        "password": "securepassword123",
        "full_name": "First User",
    }
    first = client.post("/auth/register", json=payload)
    assert first.status_code == status.HTTP_201_CREATED

    second = client.post(
        "/auth/register",
        json={"email": "DUP@example.com", "password": "anotherpassword"},
    )
    assert second.status_code == status.HTTP_409_CONFLICT
    assert second.json() == {"detail": "Email already registered"}


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "not-an-email", "password": "securepassword123"},
        {"email": "   ", "password": "securepassword123"},
        {"email": "user@example.com", "password": "short"},
        {"email": "user@example.com"},
        {"password": "securepassword123"},
    ],
)
def test_register_validation_errors_return_422(client, payload):
    response = client.post("/auth/register", json=payload)
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


# --- POST /auth/login ---


def test_login_success_returns_bearer_token(client):
    client.post(
        "/auth/register",
        json={
            "email": "ziad@example.com",
            "password": "securepassword123",
            "full_name": "Ziad",
        },
    )

    first_login = client.post(
        "/auth/login",
        json={"email": "ZIAD@example.com", "password": "securepassword123"},
    )
    second_login = client.post(
        "/auth/login",
        json={"email": "ziad@example.com", "password": "securepassword123"},
    )

    assert first_login.status_code == status.HTTP_200_OK
    data = first_login.json()
    assert data["token_type"] == "bearer"
    assert data["access_token"].startswith("mock-token-")
    assert second_login.status_code == status.HTTP_200_OK
    assert second_login.json()["access_token"] != data["access_token"]


def test_login_wrong_password_returns_401(client):
    client.post(
        "/auth/register",
        json={"email": "ziad@example.com", "password": "securepassword123"},
    )

    response = client.post(
        "/auth/login",
        json={"email": "ziad@example.com", "password": "wrongpassword"},
    )

    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    assert response.json() == {"detail": "Invalid email or password"}


def test_login_unknown_email_returns_401(client):
    response = client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "securepassword123"},
    )

    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    assert response.json() == {"detail": "Invalid email or password"}


def test_login_invalid_email_returns_422(client):
    response = client.post(
        "/auth/login",
        json={"email": "invalid", "password": "securepassword123"},
    )
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


# --- GET /auth/me ---


def test_get_me_success(client):
    client.post(
        "/auth/register",
        json={
            "email": "ziad@example.com",
            "password": "securepassword123",
            "full_name": "Ziad Nasser",
        },
    )
    login_resp = client.post(
        "/auth/login",
        json={"email": "ziad@example.com", "password": "securepassword123"},
    )
    token = login_resp.json()["access_token"]

    me_resp = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert me_resp.status_code == status.HTTP_200_OK
    data = me_resp.json()
    assert data["email"] == "ziad@example.com"
    assert data["full_name"] == "Ziad Nasser"
    assert "password" not in data


def test_get_me_missing_header_returns_401(client):
    response = client.get("/auth/me")
    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    assert response.json() == {"detail": "Missing or invalid authorization header"}


def test_get_me_non_bearer_scheme_returns_401(client):
    response = client.get("/auth/me", headers={"Authorization": "Basic abc123"})
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


def test_get_me_invalid_token_returns_401(client):
    response = client.get("/auth/me", headers={"Authorization": "Bearer fake-token"})
    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    assert response.json() == {"detail": "Invalid or expired token"}


# --- Service Error Mapping via Dependency Override ---


def test_register_propagates_conflict_error_from_service(client):
    mock_service = AsyncMock()
    mock_service.register.side_effect = ConflictError("Duplicate from DB")
    app.dependency_overrides[get_auth_service] = lambda: mock_service

    response = client.post(
        "/auth/register",
        json={"email": "ziad@example.com", "password": "securepassword123"},
    )

    assert response.status_code == status.HTTP_409_CONFLICT
    assert response.json() == {"detail": "Duplicate from DB"}


def test_get_me_propagates_unauthorized_error_from_service(client):
    mock_service = AsyncMock()
    mock_service.get_me.side_effect = UnauthorizedError("Token revoked")
    app.dependency_overrides[get_auth_service] = lambda: mock_service

    response = client.get("/auth/me", headers={"Authorization": "Bearer any-token"})

    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    assert response.json() == {"detail": "Token revoked"}
