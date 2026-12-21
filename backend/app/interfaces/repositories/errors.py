class RepositoryError(Exception):
    """Base exception for storage-agnostic repository errors."""


class DuplicateEntityError(RepositoryError):
    """Raised when inserting or updating violates a uniqueness constraint."""

    def __init__(
        self,
        message: str = "",
        *,
        entity: str | None = None,
        field: str | None = None,
        value: str | None = None,
        constraint: str | None = None,
    ) -> None:
        self.entity = entity
        self.field = field
        self.value = value
        self.constraint = constraint
        if not message:
            parts = [part for part in (entity, field) if part]
            detail = ".".join(parts) if parts else "entity"
            message = f"Duplicate {detail}"
            if value is not None:
                message = f"{message}: {value}"
        super().__init__(message)
