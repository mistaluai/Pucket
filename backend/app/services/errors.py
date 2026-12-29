class DomainError(Exception):
    """Base class for domain errors mapped to HTTP responses."""

    default_code: str = "DOMAIN_ERROR"

    def __init__(self, message: str = "", *, code: str | None = None) -> None:
        super().__init__(message)
        self.code: str = code or self.default_code


class ConflictError(DomainError):
    """Raised when an operation conflicts with current resource state."""

    default_code = "CONFLICT"


class NotFoundError(DomainError):
    """Raised when a requested resource does not exist."""

    default_code = "NOT_FOUND"


class UnauthorizedError(DomainError):
    """Raised when authentication credentials are invalid."""

    default_code = "UNAUTHORIZED"


class ForbiddenError(DomainError):
    """Raised when an authenticated user lacks permission for an action."""

    default_code = "FORBIDDEN"


class BadRequestError(DomainError):
    """Raised when a request contains invalid domain arguments (e.g. malformed cursor)."""

    default_code = "BAD_REQUEST"


class GoneError(DomainError):
    """Raised when a previously available resource has expired (e.g. run payload)."""

    default_code = "GONE"
