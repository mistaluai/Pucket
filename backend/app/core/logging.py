from __future__ import annotations

from contextvars import ContextVar
import logging
import sys

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
user_id_var: ContextVar[str | None] = ContextVar("user_id", default=None)

_HANDLER_NAME = "pucket_console"


class _RequestContextFilter(logging.Filter):
    """Attach request_id and user_id from contextvars (or extra) to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "request_id") or record.request_id is None:
            record.request_id = request_id_var.get() or "-"
        if not hasattr(record, "user_id") or record.user_id is None:
            record.user_id = user_id_var.get() or "-"
        return True


def configure_logging(level: str = "INFO") -> None:
    """Configure structured console logging for the 'app' logger hierarchy."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    app_logger = logging.getLogger("app")
    app_logger.setLevel(numeric_level)
    app_logger.propagate = True

    for existing in app_logger.handlers:
        if getattr(existing, "name", None) == _HANDLER_NAME:
            existing.setLevel(numeric_level)
            return

    handler = logging.StreamHandler(sys.stdout)
    handler.name = _HANDLER_NAME
    handler.setLevel(numeric_level)
    handler.addFilter(_RequestContextFilter())
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s %(levelname)s [%(name)s] "
            "request_id=%(request_id)s user_id=%(user_id)s %(message)s"
        )
    )
    app_logger.addHandler(handler)
