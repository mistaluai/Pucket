import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
from unittest.mock import AsyncMock

from fastapi import status
import pytest

from app.core.dependencies import get_auth_service
from app.main import app
from app.models.constants import MAX_EMAIL_LENGTH, MAX_FULL_NAME_LENGTH
from app.repositories.mock.auth_mock_repository import MockAuthRepository
from app.repositories.mock.unit_of_work import MockUnitOfWork
from app.schemas.auth import LoginRequest, MAX_PASSWORD_LENGTH, RegisterRequest
from app.schemas.projects import AddProjectMemberRequest
from app.security.password_hasher import PasswordHasher
from app.security.token_generator import TokenGenerator
from app.services.auth_service import AuthService
from app.services.errors import ConflictError, UnauthorizedError


class FakeClock:
    def __init__(self) -> None:
        self.current = datetime.now(timezone.utc)

    def now(self) -> datetime:
        return self.current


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


def test_email_is_trimmed_and_case_normalized_for_register_and_login(client):
    register_response = client.post(
        "/auth/register",
        json={
            "email": "  MixedCase@Example.COM  ",
            "password": "securepassword123",
        },
    )

    assert register_response.status_code == status.HTTP_201_CREATED
    assert register_response.json()["email"] == "mixedcase@example.com"

    login_response = client.post(
        "/auth/login",
        json={
            "email": " MIXEDCASE@EXAMPLE.COM ",
            "password": "securepassword123",
        },
    )

    assert login_response.status_code == status.HTTP_200_OK
    assert login_response.json()["token_type"] == "bearer"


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
    assert second.json() == {
        "detail": "Email already registered",
        "code": "CONFLICT",
    }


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


@pytest.mark.parametrize(
    "email",
    [
        "plainaddress",
        "missing-domain@",
        "@missing-local-part.com",
        "missing-dot@example",
        "two@@example.com",
        "has whitespace@example.com",
    ],
)
def test_register_rejects_invalid_email_formats(client, email):
    response = client.post(
        "/auth/register",
        json={"email": email, "password": "securepassword123"},
    )

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_register_accepts_password_at_minimum_length(client):
    response = client.post(
        "/auth/register",
        json={"email": "minimum@example.com", "password": "12345678"},
    )

    assert response.status_code == status.HTTP_201_CREATED


def test_password_is_not_trimmed_or_normalized(client):
    password = "  securepassword123  "
    client.post(
        "/auth/register",
        json={"email": "whitespace-password@example.com", "password": password},
    )

    exact_password_response = client.post(
        "/auth/login",
        json={
            "email": "whitespace-password@example.com",
            "password": password,
        },
    )
    trimmed_password_response = client.post(
        "/auth/login",
        json={
            "email": "whitespace-password@example.com",
            "password": password.strip(),
        },
    )

    assert exact_password_response.status_code == status.HTTP_200_OK
    assert trimmed_password_response.status_code == status.HTTP_401_UNAUTHORIZED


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
    assert data["access_token"].startswith("pck_")
    assert len(data["access_token"]) >= 40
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
    assert response.json() == {
        "detail": "Invalid email or password",
        "code": "UNAUTHORIZED",
    }


def test_login_unknown_email_returns_401(client):
    response = client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "securepassword123"},
    )

    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    assert response.json() == {
        "detail": "Invalid email or password",
        "code": "UNAUTHORIZED",
    }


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
    assert response.json() == {
        "detail": "Missing or invalid authorization header",
        "code": "UNAUTHORIZED",
    }


def test_get_me_non_bearer_scheme_returns_401(client):
    response = client.get("/auth/me", headers={"Authorization": "Basic abc123"})
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


def test_get_me_invalid_token_returns_401(client):
    response = client.get("/auth/me", headers={"Authorization": "Bearer fake-token"})
    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    assert response.json() == {
        "detail": "Invalid or expired token",
        "code": "UNAUTHORIZED",
    }


def test_get_me_rejects_expired_token(client):
    repository = MockAuthRepository()
    clock = FakeClock()
    service = AuthService(
        uow=MockUnitOfWork(auth=repository),
        password_hasher=PasswordHasher(),
        token_generator=TokenGenerator(),
        clock=clock,
        access_token_ttl=timedelta(minutes=5),
    )
    app.dependency_overrides[get_auth_service] = lambda: service

    client.post(
        "/auth/register",
        json={"email": "expired@example.com", "password": "securepassword123"},
    )
    login_response = client.post(
        "/auth/login",
        json={"email": "expired@example.com", "password": "securepassword123"},
    )
    token = login_response.json()["access_token"]

    clock.current += timedelta(minutes=5, seconds=1)
    response = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    assert response.json() == {
        "detail": "Invalid or expired token",
        "code": "UNAUTHORIZED",
    }


def test_get_me_rejects_revoked_token(client):
    repository = MockAuthRepository()
    service = AuthService(
        uow=MockUnitOfWork(auth=repository),
        password_hasher=PasswordHasher(),
        token_generator=TokenGenerator(),
        clock=FakeClock(),
    )
    app.dependency_overrides[get_auth_service] = lambda: service

    client.post(
        "/auth/register",
        json={"email": "revoked@example.com", "password": "securepassword123"},
    )
    login_response = client.post(
        "/auth/login",
        json={"email": "revoked@example.com", "password": "securepassword123"},
    )
    token = login_response.json()["access_token"]
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    session = asyncio.run(repository.get_by_token_hash(token_hash))
    assert session is not None
    asyncio.run(repository.revoke(session.id))

    response = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    assert response.json() == {
        "detail": "Invalid or expired token",
        "code": "UNAUTHORIZED",
    }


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
    assert response.json() == {"detail": "Duplicate from DB", "code": "CONFLICT"}


def test_get_me_propagates_unauthorized_error_from_service(client):
    mock_service = AsyncMock()
    mock_service.resolve_token.side_effect = UnauthorizedError("Token revoked")
    app.dependency_overrides[get_auth_service] = lambda: mock_service

    response = client.get("/auth/me", headers={"Authorization": "Bearer any-token"})

    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    assert response.json() == {"detail": "Token revoked", "code": "UNAUTHORIZED"}
    mock_service.resolve_token.assert_awaited_once_with("any-token")


def test_protected_route_uses_overridden_auth_service(client):
    repository = MockAuthRepository()
    service = AuthService(
        uow=MockUnitOfWork(auth=repository),
        password_hasher=PasswordHasher(),
        token_generator=TokenGenerator(),
        clock=FakeClock(),
    )
    app.dependency_overrides[get_auth_service] = lambda: service

    client.post(
        "/auth/register",
        json={"email": "override@example.com", "password": "securepassword123"},
    )
    login_response = client.post(
        "/auth/login",
        json={"email": "override@example.com", "password": "securepassword123"},
    )
    token = login_response.json()["access_token"]

    response = client.get("/projects", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {"items": [], "next_cursor": None}


def test_login_unknown_email_still_verifies_dummy_hash(client):
    class SpyHasher:
        def __init__(self) -> None:
            self.hash_calls = 0
            self.verify_calls = 0

        def hash(self, password: str) -> str:
            self.hash_calls += 1
            return "dummy-hash"

        def verify(self, password: str, password_hash: str) -> bool:
            self.verify_calls += 1
            return False

    repository = MockAuthRepository()
    hasher = SpyHasher()
    service = AuthService(
        uow=MockUnitOfWork(auth=repository),
        password_hasher=hasher,
        token_generator=TokenGenerator(),
        clock=FakeClock(),
    )
    app.dependency_overrides[get_auth_service] = lambda: service

    first = client.post(
        "/auth/login",
        json={"email": "missing1@example.com", "password": "wrongpassword"},
    )
    second = client.post(
        "/auth/login",
        json={"email": "missing2@example.com", "password": "wrongpassword"},
    )

    assert first.status_code == status.HTTP_401_UNAUTHORIZED
    assert second.status_code == status.HTTP_401_UNAUTHORIZED
    assert hasher.hash_calls == 1
    assert hasher.verify_calls == 2


def test_password_hashing_and_verification_run_off_event_loop(client):
    events: list[tuple[str, bool]] = []

    def _has_running_loop() -> bool:
        try:
            asyncio.get_running_loop()
            return True
        except RuntimeError:
            return False

    class LoopCheckingHasher:
        def hash(self, password: str) -> str:
            events.append(("hash", _has_running_loop()))
            return f"hashed:{password}"

        def verify(self, password: str, password_hash: str) -> bool:
            events.append(("verify", _has_running_loop()))
            return password_hash == f"hashed:{password}"

    repository = MockAuthRepository()
    service = AuthService(
        uow=MockUnitOfWork(auth=repository),
        password_hasher=LoopCheckingHasher(),
        token_generator=TokenGenerator(),
        clock=FakeClock(),
    )
    app.dependency_overrides[get_auth_service] = lambda: service

    reg = client.post(
        "/auth/register",
        json={"email": "thread@example.com", "password": "securepassword123"},
    )
    ok_login = client.post(
        "/auth/login",
        json={"email": "thread@example.com", "password": "securepassword123"},
    )
    missing_login = client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "securepassword123"},
    )

    assert reg.status_code == status.HTTP_201_CREATED
    assert ok_login.status_code == status.HTTP_200_OK
    assert missing_login.status_code == status.HTTP_401_UNAUTHORIZED
    assert events == [
        ("hash", False),
        ("verify", False),
        ("hash", False),
        ("verify", False),
    ]


def test_register_and_login_enforce_max_password_length(client):
    exact_max = "a" * MAX_PASSWORD_LENGTH
    oversized = "a" * (MAX_PASSWORD_LENGTH + 1)

    reg_ok = client.post(
        "/auth/register",
        json={"email": "max-len@example.com", "password": exact_max},
    )
    login_ok = client.post(
        "/auth/login",
        json={"email": "max-len@example.com", "password": exact_max},
    )
    reg_too_long = client.post(
        "/auth/register",
        json={"email": "too-long@example.com", "password": oversized},
    )
    login_too_long = client.post(
        "/auth/login",
        json={"email": "max-len@example.com", "password": oversized},
    )

    assert reg_ok.status_code == status.HTTP_201_CREATED
    assert login_ok.status_code == status.HTTP_200_OK
    assert reg_too_long.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert login_too_long.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_auth_and_project_email_schemas_use_casefold():
    raw_email = "  Straße@Example.COM  "

    assert (
        RegisterRequest(email=raw_email, password="securepassword123").email
        == "strasse@example.com"
    )
    assert (
        LoginRequest(email=raw_email, password="securepassword123").email
        == "strasse@example.com"
    )
    assert AddProjectMemberRequest(email=raw_email).email == "strasse@example.com"


def test_auth_endpoints_reject_oversized_email_and_full_name(client):
    oversized_email = f"{'a' * MAX_EMAIL_LENGTH}@example.com"
    oversized_name = "n" * (MAX_FULL_NAME_LENGTH + 1)

    reg_email = client.post(
        "/auth/register",
        json={"email": oversized_email, "password": "securepassword123"},
    )
    login_email = client.post(
        "/auth/login",
        json={"email": oversized_email, "password": "securepassword123"},
    )
    reg_name = client.post(
        "/auth/register",
        json={
            "email": "valid@example.com",
            "password": "securepassword123",
            "full_name": oversized_name,
        },
    )

    assert reg_email.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert login_email.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert reg_name.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert reg_name.json()["code"] == "VALIDATION_ERROR"


def test_logout_revokes_session_and_blocks_subsequent_requests(client):
    login_resp = client.post(
        "/auth/login",
        json={"email": "owner@pucket.dev", "password": "password123"},
    )
    assert login_resp.status_code == status.HTTP_200_OK
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    assert client.get("/auth/me", headers=headers).status_code == status.HTTP_200_OK

    logout_resp = client.post("/auth/logout", headers=headers)
    assert logout_resp.status_code == status.HTTP_200_OK
    assert logout_resp.json() == {"status": "logged_out"}

    # Token is now revoked and rejected by both /auth/me and /auth/logout
    me_after = client.get("/auth/me", headers=headers)
    assert me_after.status_code == status.HTTP_401_UNAUTHORIZED
    assert me_after.json()["code"] == "UNAUTHORIZED"

    logout_again = client.post("/auth/logout", headers=headers)
    assert logout_again.status_code == status.HTTP_401_UNAUTHORIZED

    # Missing header returns 401
    assert client.post("/auth/logout").status_code == status.HTTP_401_UNAUTHORIZED
