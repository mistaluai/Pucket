import asyncio
from concurrent.futures import Executor, ThreadPoolExecutor
from datetime import timedelta
import hashlib
import logging
import secrets
import threading
from typing import Any, Callable, TypeVar
from weakref import WeakKeyDictionary

from app.interfaces.repositories.errors import DuplicateEntityError
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.interfaces.security.auth_security import (
    ClockProtocol,
    PasswordHasherProtocol,
    TokenGeneratorProtocol,
)
from app.interfaces.services.auth_service import AuthServiceProtocol
from app.interfaces.services.auth_token_resolver import AuthTokenResolverProtocol
from app.models.auth import UserRecord
from app.models.constants import (
    ARGON2_MAX_CONCURRENCY,
    MAX_EMAIL_LENGTH,
    MAX_FULL_NAME_LENGTH,
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
)
from app.schemas.auth import LogoutResponse, TokenResponse, UserResponse
from app.services.errors import BadRequestError, ConflictError, UnauthorizedError
from app.services.validators import normalize_email, validate_email

_T = TypeVar("_T")
_DUMMY_HASH_BY_HASHER: WeakKeyDictionary[object, str] = WeakKeyDictionary()
_DEFAULT_HASHER_EXECUTOR: ThreadPoolExecutor | None = None
_DEFAULT_HASHER_EXECUTOR_LOCK = threading.Lock()
logger = logging.getLogger(__name__)


def _get_default_hasher_executor() -> ThreadPoolExecutor:
    global _DEFAULT_HASHER_EXECUTOR
    if _DEFAULT_HASHER_EXECUTOR is None:
        with _DEFAULT_HASHER_EXECUTOR_LOCK:
            if _DEFAULT_HASHER_EXECUTOR is None:
                _DEFAULT_HASHER_EXECUTOR = ThreadPoolExecutor(
                    max_workers=ARGON2_MAX_CONCURRENCY,
                    thread_name_prefix="argon2",
                )
    return _DEFAULT_HASHER_EXECUTOR


class AuthService(AuthServiceProtocol, AuthTokenResolverProtocol):
    """Authentication service coordinating auth persistence through UnitOfWork."""

    def __init__(
        self,
        uow: UnitOfWorkProtocol,
        password_hasher: PasswordHasherProtocol,
        token_generator: TokenGeneratorProtocol,
        clock: ClockProtocol,
        access_token_ttl: timedelta = timedelta(minutes=30),
        dummy_password_hash: str | None = None,
        hasher_executor: Executor | None = None,
    ) -> None:
        self._uow = uow
        self._password_hasher = password_hasher
        self._token_generator = token_generator
        self._clock = clock
        self._access_token_ttl = access_token_ttl
        self._dummy_password_hash = dummy_password_hash
        self._hasher_executor: Executor = (
            hasher_executor
            if hasher_executor is not None
            else _get_default_hasher_executor()
        )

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
        if len(full_name) > MAX_FULL_NAME_LENGTH:
            raise BadRequestError(
                f"Full name must be at most {MAX_FULL_NAME_LENGTH} characters long"
            )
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

    async def _run_hasher(self, func: Callable[..., _T], *args: Any) -> _T:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._hasher_executor, func, *args)

    async def _get_dummy_password_hash(self) -> str:
        if self._dummy_password_hash is not None:
            return self._dummy_password_hash

        try:
            cached = _DUMMY_HASH_BY_HASHER.get(self._password_hasher)
        except TypeError:
            cached = None

        if cached is not None:
            self._dummy_password_hash = cached
            return cached

        computed = await self._run_hasher(
            self._password_hasher.hash,
            secrets.token_urlsafe(32),
        )
        self._dummy_password_hash = computed
        try:
            _DUMMY_HASH_BY_HASHER[self._password_hasher] = computed
        except TypeError:
            pass
        return computed

    async def register(
        self, email: str, password: str, full_name: str | None
    ) -> UserResponse:
        normalized_email = validate_email(email)
        validated_password = self._validate_password(password)
        normalized_full_name = self._normalize_full_name(full_name)

        async with self._uow:
            existing_user = await self._uow.auth.get_by_email(normalized_email)
        if existing_user is not None:
            logger.warning("Registration rejected: email already registered")
            raise ConflictError("Email already registered")

        password_hash = await self._run_hasher(
            self._password_hasher.hash, validated_password
        )
        try:
            async with self._uow:
                user = await self._uow.auth.create_user(
                    email=normalized_email,
                    password_hash=password_hash,
                    full_name=normalized_full_name,
                    created_at=self._clock.now(),
                )
        except DuplicateEntityError as exc:
            logger.warning(
                "Registration rejected by repository: email already registered"
            )
            raise ConflictError("Email already registered") from exc
        logger.info("User registered: user_id=%s", user.id)
        return self._public_user(user)

    async def login(self, email: str, password: str) -> TokenResponse:
        validated_password = self._validate_login_password(password)
        if not isinstance(email, str):
            raise BadRequestError("Email must be a string")
        if len(email) > MAX_EMAIL_LENGTH:
            raise BadRequestError(
                f"Email must be at most {MAX_EMAIL_LENGTH} characters long"
            )
        normalized_email = normalize_email(email)

        async with self._uow:
            user = await self._uow.auth.get_by_email(normalized_email)

        password_hash = (
            user.password_hash
            if user is not None
            else await self._get_dummy_password_hash()
        )
        valid_password = await self._run_hasher(
            self._password_hasher.verify,
            validated_password,
            password_hash,
        )
        if user is None or not valid_password or not user.is_active:
            logger.warning("Login failed: invalid credentials or inactive user")
            raise UnauthorizedError("Invalid email or password")

        token = self._token_generator.generate()
        now = self._clock.now()
        async with self._uow:
            await self._uow.auth.create_session(
                user_id=user.id,
                token_hash=self._token_hash(token),
                expires_at=now + self._access_token_ttl,
                created_at=now,
            )
        logger.info("Login succeeded: user_id=%s", user.id)
        return TokenResponse(access_token=token, token_type="bearer")

    async def resolve_token(self, token: str) -> UserRecord:
        if not isinstance(token, str) or not token.strip():
            raise UnauthorizedError("Invalid or expired token")
        token_hash = self._token_hash(token)
        now = self._clock.now()

        async with self._uow:
            session = await self._uow.auth.get_by_token_hash(token_hash)
            if (
                session is None
                or session.revoked_at is not None
                or session.expires_at <= now
            ):
                logger.warning(
                    "Token resolution failed: invalid, expired, or revoked token"
                )
                raise UnauthorizedError("Invalid or expired token")
            user = await self._uow.auth.get_by_id(session.user_id)

        if user is None or not user.is_active:
            logger.warning("Token resolution failed: missing or inactive user")
            raise UnauthorizedError("Invalid or expired token")
        return user

    async def logout(self, token: str) -> LogoutResponse:
        if not isinstance(token, str) or not token.strip():
            raise UnauthorizedError("Invalid or expired token")
        token_hash = self._token_hash(token)
        now = self._clock.now()

        async with self._uow:
            session = await self._uow.auth.get_by_token_hash(token_hash)
            if (
                session is None
                or session.revoked_at is not None
                or session.expires_at <= now
            ):
                logger.warning("Logout failed: invalid, expired, or revoked token")
                raise UnauthorizedError("Invalid or expired token")
            user = await self._uow.auth.get_by_id(session.user_id)
            if user is None or not user.is_active:
                logger.warning("Logout failed: missing or inactive user")
                raise UnauthorizedError("Invalid or expired token")
            await self._uow.auth.revoke(session.id, revoked_at=now)

        logger.info("User logged out: user_id=%s", user.id)
        return LogoutResponse()

    async def get_me(self, token: str) -> UserResponse:
        return self._public_user(await self.resolve_token(token))
