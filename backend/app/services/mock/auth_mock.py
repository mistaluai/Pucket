import hashlib

from app.interfaces.services.auth_service import AuthServiceProtocol
from app.repositories.mock.auth_mock_repository import MockAuthRepository, UserRecord
from app.schemas.auth import TokenResponse, UserResponse
from app.services.errors import ConflictError, UnauthorizedError


class AuthService(AuthServiceProtocol):
    """Service layer managing authentication via a shared mock repository."""

    def __init__(self, repository: MockAuthRepository) -> None:
        self._repository = repository

    @staticmethod
    def _hash_password(password: str) -> str:
        return hashlib.sha256(password.encode("utf-8")).hexdigest()

    @staticmethod
    def _public_user(user: UserRecord) -> UserResponse:
        return UserResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            created_at=user.created_at,
        )

    async def register(
        self, email: str, password: str, full_name: str | None
    ) -> UserResponse:
        normalized_email = email.strip().lower()
        if self._repository.get_user_by_email(normalized_email) is not None:
            raise ConflictError("Email already registered")

        user = self._repository.create_user(
            email=normalized_email,
            password_hash=self._hash_password(password),
            full_name=full_name,
        )
        return self._public_user(user)

    async def login(self, email: str, password: str) -> TokenResponse:
        user = self._repository.get_user_by_email(email)
        if user is None or user.password_hash != self._hash_password(password):
            raise UnauthorizedError("Invalid email or password")

        token = self._repository.create_token(user.id)
        return TokenResponse(access_token=token, token_type="bearer")

    async def get_me(self, token: str) -> UserResponse:
        user = self._repository.get_user_by_token(token)
        if user is None:
            raise UnauthorizedError("Invalid or expired token")

        return self._public_user(user)
