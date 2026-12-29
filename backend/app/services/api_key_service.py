import logging
from uuid import UUID

from app.interfaces.repositories.errors import DuplicateEntityError
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.interfaces.security.auth_security import (
    ApiKeyGeneratorProtocol,
    ClockProtocol,
)
from app.interfaces.services.api_key_service import ApiKeyServiceProtocol
from app.models.api_key import ApiKeyRecord
from app.models.constants import (
    API_KEY_DISPLAY_PREFIX_LENGTH,
    API_KEY_LAST_USED_DEBOUNCE_SECONDS,
    API_KEY_PREFIX,
    MAX_API_KEY_NAME_LENGTH,
)
from app.schemas.api_keys import (
    ApiKeyResponse,
    CreateApiKeyRequest,
    CreateApiKeyResponse,
    RevokeApiKeyResponse,
)
from app.schemas.common import CursorPaginatedResponse
from app.security.clock import SystemClock
from app.security.token_generator import TokenGenerator, hash_token
from app.services.errors import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
)
from app.services.validators import validate_non_blank_str, validate_uuid

logger = logging.getLogger(__name__)


class ApiKeyService(ApiKeyServiceProtocol):
    """Business logic for project-scoped API keys."""

    def __init__(
        self,
        uow: UnitOfWorkProtocol,
        key_generator: ApiKeyGeneratorProtocol | None = None,
        clock: ClockProtocol | None = None,
        last_used_debounce_seconds: int = API_KEY_LAST_USED_DEBOUNCE_SECONDS,
    ) -> None:
        self._uow = uow
        self._key_generator: ApiKeyGeneratorProtocol = key_generator or TokenGenerator()
        self._clock: ClockProtocol = clock or SystemClock()
        self._last_used_debounce_seconds = last_used_debounce_seconds

    @staticmethod
    def _validate_limit(limit: int) -> int:
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= 100
        ):
            raise BadRequestError("Limit must be between 1 and 100.")
        return limit

    @staticmethod
    def _validate_cursor(cursor: str | None) -> str | None:
        if cursor is not None and (not isinstance(cursor, str) or not cursor):
            raise BadRequestError("Cursor must be a non-empty string.")
        return cursor

    @staticmethod
    def _to_response(record: ApiKeyRecord) -> ApiKeyResponse:
        return ApiKeyResponse(
            id=record.id,
            project_id=record.project_id,
            name=record.name,
            key_prefix=record.key_prefix,
            created_by=record.created_by,
            created_at=record.created_at,
            last_used_at=record.last_used_at,
            revoked_at=record.revoked_at,
        )

    async def create_api_key(
        self,
        project_id: UUID,
        actor_id: UUID,
        request: CreateApiKeyRequest,
    ) -> CreateApiKeyResponse:
        project_id = validate_uuid(project_id, "Project ID")
        actor_id = validate_uuid(actor_id, "Actor ID")
        name = validate_non_blank_str(request.name, "API key name")
        if "\x00" in name:
            raise BadRequestError("API key name must not contain NUL bytes.")
        if len(name) > MAX_API_KEY_NAME_LENGTH:
            raise BadRequestError(
                f"API key name must be at most {MAX_API_KEY_NAME_LENGTH} characters."
            )

        raw_key = self._key_generator.generate_api_key()
        key_prefix = raw_key[:API_KEY_DISPLAY_PREFIX_LENGTH]
        key_hash = hash_token(raw_key)
        now = self._clock.now()

        async with self._uow:
            try:
                record = await self._uow.api_keys.create_api_key(
                    project_id=project_id,
                    name=name,
                    key_prefix=key_prefix,
                    key_hash=key_hash,
                    created_by=actor_id,
                    created_at=now,
                )
            except DuplicateEntityError as exc:
                raise ConflictError(
                    f"API key '{name}' already exists in project '{project_id}'.",
                    code="API_KEY_ALREADY_EXISTS",
                ) from exc

        logger.info(
            "API key created: project_id=%s api_key_id=%s key_prefix=%s created_by=%s",
            project_id,
            record.id,
            record.key_prefix,
            actor_id,
        )
        return CreateApiKeyResponse(
            id=record.id,
            project_id=record.project_id,
            name=record.name,
            key_prefix=record.key_prefix,
            created_by=record.created_by,
            created_at=record.created_at,
            last_used_at=record.last_used_at,
            revoked_at=record.revoked_at,
            raw_key=raw_key,
        )

    async def list_api_keys(
        self,
        project_id: UUID,
        *,
        include_revoked: bool = False,
        cursor: str | None = None,
        limit: int = 50,
    ) -> CursorPaginatedResponse[ApiKeyResponse]:
        project_id = validate_uuid(project_id, "Project ID")
        if not isinstance(include_revoked, bool):
            raise BadRequestError("include_revoked must be a boolean.")
        cursor = self._validate_cursor(cursor)
        limit = self._validate_limit(limit)

        async with self._uow:
            try:
                records, next_cursor = await self._uow.api_keys.list_api_keys(
                    project_id=project_id,
                    include_revoked=include_revoked,
                    cursor=cursor,
                    limit=limit,
                )
            except ValueError as exc:
                raise BadRequestError(str(exc)) from exc

        return CursorPaginatedResponse(
            items=[self._to_response(record) for record in records],
            next_cursor=next_cursor,
        )

    async def revoke_api_key(
        self,
        project_id: UUID,
        api_key_id: UUID,
    ) -> RevokeApiKeyResponse:
        project_id = validate_uuid(project_id, "Project ID")
        api_key_id = validate_uuid(api_key_id, "API key ID")
        now = self._clock.now()

        async with self._uow:
            record = await self._uow.api_keys.revoke(
                project_id=project_id,
                api_key_id=api_key_id,
                revoked_at=now,
            )
            if record is None:
                raise NotFoundError(
                    f"API key '{api_key_id}' not found in project '{project_id}'.",
                    code="API_KEY_NOT_FOUND",
                )
            if record.revoked_at is None:
                raise RuntimeError(
                    f"Repository returned revoked API key without revoked_at: '{api_key_id}'."
                )

        logger.info(
            "API key revoked: project_id=%s api_key_id=%s",
            project_id,
            api_key_id,
        )
        return RevokeApiKeyResponse(
            status="revoked",
            project_id=record.project_id,
            api_key_id=record.id,
            revoked_at=record.revoked_at,
        )

    async def resolve_api_key(
        self,
        raw_key: str,
        *,
        expected_project_id: UUID | None = None,
        touch_last_used: bool = True,
    ) -> ApiKeyRecord:
        if (
            not isinstance(raw_key, str)
            or not raw_key.startswith(API_KEY_PREFIX)
            or len(raw_key) <= len(API_KEY_PREFIX)
        ):
            raise UnauthorizedError(
                "Invalid or revoked API key", code="INVALID_API_KEY"
            )

        key_hash = hash_token(raw_key)
        now = self._clock.now()
        async with self._uow:
            record = await self._uow.api_keys.get_by_key_hash(key_hash)
            if record is None or record.revoked_at is not None:
                logger.warning("API key resolution failed: invalid or revoked key")
                raise UnauthorizedError(
                    "Invalid or revoked API key", code="INVALID_API_KEY"
                )
            if (
                expected_project_id is not None
                and record.project_id != expected_project_id
            ):
                logger.warning(
                    "API key project mismatch: api_key_id=%s key_project_id=%s target_project_id=%s",
                    record.id,
                    record.project_id,
                    expected_project_id,
                )
                raise ForbiddenError(
                    "API key is not authorized for this project.",
                    code="API_KEY_PROJECT_MISMATCH",
                )
            if touch_last_used:
                await self._uow.api_keys.touch_last_used(
                    record.id,
                    used_at=now,
                    min_interval_seconds=self._last_used_debounce_seconds,
                )
        return record
