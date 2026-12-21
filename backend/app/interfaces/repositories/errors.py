class RepositoryError(Exception):
    """Base exception for storage-agnostic repository errors."""


class DuplicateEntityError(RepositoryError):
    """Raised when inserting or updating violates a uniqueness constraint."""
