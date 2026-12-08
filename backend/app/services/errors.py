class ConflictError(Exception):
    """Raised when an operation conflicts with current resource state."""


class NotFoundError(Exception):
    """Raised when a requested resource does not exist."""


class UnauthorizedError(Exception):
    """Raised when authentication credentials are invalid."""
