"""Pure-Python validation and domain constants shared across layers."""

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128

SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
SLUG_MAX_LENGTH = 100
RESERVED_LABEL_NAMES = frozenset({"latest"})

VALID_RUN_SOURCES = frozenset({"playground", "sdk"})
VALID_RUN_STATUSES = frozenset({"success", "error", "timeout"})
