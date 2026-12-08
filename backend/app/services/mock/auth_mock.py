from datetime import datetime, timezone
from uuid import uuid4

from services.errors import ConflictError, UnauthorizedError
from schemas.auth import UserResponse, TokenResponse

# In-memory mock stores (persist across requests)
_USERS_BY_EMAIL: dict[str, dict] = {}
_TOKENS: dict[str, str] = {}  # Maps access token -> user email


class AuthService:
    async def register(
        self, email: str, password: str, full_name: str | None
    ) -> UserResponse:
        normalized_email = email.strip().lower()
        if normalized_email in _USERS_BY_EMAIL:
            raise ConflictError("Email already registered")

        user = {
            "id": uuid4(),
            "email": normalized_email,
            "password": password,
            "full_name": full_name,
            "created_at": datetime.now(timezone.utc),
        }
        _USERS_BY_EMAIL[normalized_email] = user
        return self._public_user(user)

    def _public_user(self, user: dict) -> UserResponse:
        """Strip sensitive fields before returning user data."""
        return UserResponse(
            id=user["id"],
            email=user["email"],
            full_name=user["full_name"],
            created_at=user["created_at"],
        )

    async def login(self, email: str, password: str) -> TokenResponse:
        user = _USERS_BY_EMAIL.get(email.strip().lower())
        if not user or user["password"] != password:
            raise UnauthorizedError("Invalid email or password")

        token = f"mock-token-{uuid4()}"
        _TOKENS[token] = user["email"]
        return TokenResponse(access_token=token, token_type="bearer")

    async def get_me(self, token: str) -> UserResponse:
        email = _TOKENS.get(token)
        if not email or email not in _USERS_BY_EMAIL:
            raise UnauthorizedError("Invalid or expired token")

        return self._public_user(_USERS_BY_EMAIL[email])
