import re
from typing import cast
from uuid import UUID

from app.models.constants import (
    ActorType,
    EMAIL_PATTERN,
    MAX_EMAIL_LENGTH,
    MAX_PAGE_NUMBER,
    PG_INTEGER_MAX,
    RESERVED_LABEL_NAMES,
    SLUG_MAX_LENGTH,
    SLUG_PATTERN,
    VALID_ACTOR_TYPES,
)
from app.services.errors import BadRequestError

_SLUG_RE = re.compile(SLUG_PATTERN)
_EMAIL_RE = re.compile(EMAIL_PATTERN)


def validate_slug(
    value: str,
    field_name: str,
    *,
    max_length: int = SLUG_MAX_LENGTH,
) -> str:
    if not isinstance(value, str) or not value:
        raise BadRequestError(
            f"{field_name} must be a lowercase slug using letters, numbers, and hyphens."
        )
    if len(value) > max_length:
        raise BadRequestError(
            f"{field_name} must be at most {max_length} characters long."
        )
    if not _SLUG_RE.fullmatch(value):
        raise BadRequestError(
            f"{field_name} must be a lowercase slug using letters, numbers, and hyphens."
        )
    return value


def validate_label(
    value: str,
    field_name: str = "Label",
    *,
    max_length: int = SLUG_MAX_LENGTH,
) -> str:
    value = validate_slug(value, field_name, max_length=max_length)
    if value in RESERVED_LABEL_NAMES or (value.isascii() and value.isdigit()):
        raise BadRequestError(
            f"{field_name} cannot be a reserved name ('latest') or numeric-only."
        )
    return value


def validate_pagination(
    page: int,
    page_size: int,
    *,
    max_page_size: int = 100,
) -> None:
    if isinstance(page, bool) or not isinstance(page, int) or page < 1:
        raise BadRequestError("Page must be greater than or equal to 1.")
    if page > MAX_PAGE_NUMBER:
        raise BadRequestError(f"Page must be at most {MAX_PAGE_NUMBER}.")
    if (
        isinstance(page_size, bool)
        or not isinstance(page_size, int)
        or page_size < 1
        or page_size > max_page_size
    ):
        raise BadRequestError(f"Page size must be between 1 and {max_page_size}.")


def validate_non_blank_str(
    value: str,
    field_name: str,
    *,
    strip: bool = True,
) -> str:
    if not isinstance(value, str) or not value.strip():
        raise BadRequestError(f"{field_name} cannot be blank.")
    return value.strip() if strip else value


def validate_positive_int(value: int, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise BadRequestError(f"{field_name} must be a positive integer.")
    if value > PG_INTEGER_MAX:
        raise BadRequestError(f"{field_name} must be at most {PG_INTEGER_MAX}.")
    return value


def normalize_email(value: str) -> str:
    return value.strip().casefold()


def validate_email(value: str) -> str:
    if not isinstance(value, str):
        raise BadRequestError("Invalid email address")
    normalized = normalize_email(value)
    if len(value) > MAX_EMAIL_LENGTH or len(normalized) > MAX_EMAIL_LENGTH:
        raise BadRequestError(
            f"Email must be at most {MAX_EMAIL_LENGTH} characters long"
        )
    if not _EMAIL_RE.fullmatch(normalized):
        raise BadRequestError("Invalid email address")
    return normalized


def validate_uuid(value: UUID | str, field_name: str) -> UUID:
    if isinstance(value, UUID):
        return value
    try:
        return UUID(value)
    except (TypeError, ValueError, AttributeError) as exc:
        raise BadRequestError(f"{field_name} must be a valid UUID.") from exc


def validate_actor_type(value: str, field_name: str = "Created by type") -> ActorType:
    if not isinstance(value, str) or value not in VALID_ACTOR_TYPES:
        raise BadRequestError(f"Invalid {field_name.lower()}: '{value}'.")
    return cast(ActorType, value)
