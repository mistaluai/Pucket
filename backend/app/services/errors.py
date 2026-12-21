class ConflictError(Exception):
    """Raised when an operation conflicts with current resource state."""


class NotFoundError(Exception):
    """Raised when a requested resource does not exist."""


class UnauthorizedError(Exception):
    """Raised when authentication credentials are invalid."""


class ForbiddenError(Exception):
    """Raised when an authenticated user lacks permission for an action."""


class BadRequestError(Exception):
    """Raised when a request contains invalid domain arguments (e.g. malformed cursor)."""


class GoneError(Exception):
    """Raised when a previously available resource has expired (e.g. run payload)."""
