class ConflictError(Exception):
    """Raised when an operation conflicts with current resource state."""


class NotFoundError(Exception):
    """Raised when a requested resource does not exist."""


class ValidationDomainError(Exception):
    """Raised when domain input rules fail."""
