from datetime import timedelta
import hashlib
import secrets
import asyncio
from interfaces.repositories.auth_repository import (
    SessionRepositoryProtocol,
    UserRepositoryProtocol,
)
from interfaces.repositories.errors import DuplicateEntityError
from interfaces.security.auth_security import (
    ClockProtocol,
    PasswordHasherProtocol,
    TokenGeneratorProtocol,
)
from interfaces.services.auth_service import AuthServiceProtocol
from interfaces.services.auth_token_resolver import AuthTokenResolverProtocol
from schemas.auth import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    TokenResponse,
    UserRecord,
    UserResponse,
    _EMAIL_RE,
)
from services.errors import BadRequestError, ConflictError, UnauthorizedError


class AuthService(AuthServiceProtocol, AuthTokenResolverProtocol):
    """Authentication service independent of the persistence implementation."""

    def __init__(
        self,
        users: UserRepositoryProtocol,
        sessions: SessionRepositoryProtocol,
        password_hasher: PasswordHasherProtocol,
        token_generator: TokenGeneratorProtocol,
        clock: ClockProtocol,
        access_token_ttl: timedelta = timedelta(minutes=30),
        dummy_password_hash: str | None = None,
    ) -> None:
        self._users = users
        self._sessions = sessions
        self._password_hasher = password_hasher
        self._token_generator = token_generator
        self._clock = clock
        self._access_token_ttl = access_token_ttl
        self._dummy_password_hash = dummy_password_hash

    @staticmethod
    def _normalize_email(email: str) -> str:
        return email.strip().casefold()

    @classmethod
    def _validate_email(cls, email: str) -> str:
        if not isinstance(email, str):
            raise BadRequestError("Invalid email address")
        normalized = cls._normalize_email(email)
        if not _EMAIL_RE.fullmatch(normalized):
            raise BadRequestError("Invalid email address")
        return normalized

    @staticmethod
    def _validate_password(password: str) -> str:
        if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
            raise BadRequestError(
                f"Password must be at least {MIN_PASSWORD_LENGTH} characters long"
            )
        if len(password) > MAX_PASSWORD_LENGTH:
            raise BadRequestError(
                f"Password must be at most {MAX_PASSWORD_LENGTH} characters long"
            )
        return password

    @staticmethod
    def _validate_login_password(password: str) -> str:
        if not isinstance(password, str):
            raise BadRequestError("Password must be a string")
        if len(password) > MAX_PASSWORD_LENGTH:
            raise BadRequestError(
                f"Password must be at most {MAX_PASSWORD_LENGTH} characters long"
            )
        return password

    @staticmethod
    def _normalize_full_name(full_name: str | None) -> str | None:
        if full_name is None:
            return None
        if not isinstance(full_name, str):
            raise BadRequestError("Full name must be a string")
        stripped = full_name.strip()
        return stripped or None

    @staticmethod
    def _token_hash(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @staticmethod
    def _public_user(user: UserRecord) -> UserResponse:
        return UserResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            created_at=user.created_at,
        )

    async def _get_dummy_password_hash(self) -> str:
        if self._dummy_password_hash is None:
            self._dummy_password_hash = await asyncio.to_thread(
                self._password_hasher.hash,
                secrets.token_urlsafe(32),
            )
        return self._dummy_password_hash

    async def register(
        self, email: str, password: str, full_name: str | None
    ) -> UserResponse:
        normalized_email = self._validate_email(email)
        validated_password = self._validate_password(password)
        normalized_full_name = self._normalize_full_name(full_name)
        if self._users.get_by_email(normalized_email) is not None:
            raise ConflictError("Email already registered")
        password_hash = await asyncio.to_thread(
            self._password_hasher.hash, validated_password
        )
        try:
            user = self._users.create_user(
                email=normalized_email,
                password_hash=password_hash,
                full_name=normalized_full_name,
            )
        except DuplicateEntityError as exc:
            raise ConflictError("Email already registered") from exc
        return self._public_user(user)

    async def login(self, email: str, password: str) -> TokenResponse:
        validated_password = self._validate_login_password(password)
        user = self._users.get_by_email(self._normalize_email(email))
        password_hash = (
            user.password_hash
            if user is not None
            else await self._get_dummy_password_hash()
        )
        valid_password = await asyncio.to_thread(
            self._password_hasher.verify,
            validated_password,
            password_hash,
        )
        if user is None or not valid_password or not user.is_active:
            raise UnauthorizedError("Invalid email or password")

        token = self._token_generator.generate()
        self._sessions.create_session(
            user_id=user.id,
            token_hash=self._token_hash(token),
            expires_at=self._clock.now() + self._access_token_ttl,
        )
        return TokenResponse(access_token=token, token_type="bearer")

    async def resolve_token(self, token: str) -> UserRecord:
        if not isinstance(token, str) or not token.strip():
            raise UnauthorizedError("Invalid or expired token")
        session = self._sessions.get_by_token_hash(self._token_hash(token))
        if (
            session is None
            or session.revoked_at is not None
            or session.expires_at <= self._clock.now()
        ):
            raise UnauthorizedError("Invalid or expired token")
        user = self._users.get_by_id(session.user_id)
        if user is None or not user.is_active:
            raise UnauthorizedError("Invalid or expired token")
        return user

    async def get_me(self, token: str) -> UserResponse:
        return self._public_user(await self.resolve_token(token))
