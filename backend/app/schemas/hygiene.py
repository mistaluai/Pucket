import json
import math
from typing import Any

from app.models.constants import MAX_JSON_DEPTH


def reject_nul_bytes(value: str, field_name: str = "Field") -> str:
    """Reject NUL bytes that PostgreSQL TEXT/JSONB columns cannot store."""
    if "\x00" in value:
        raise ValueError(f"{field_name} cannot contain NUL bytes.")
    return value


def validate_json_value(
    value: Any,
    *,
    field_name: str,
    max_bytes: int,
    max_depth: int = MAX_JSON_DEPTH,
) -> Any:
    """Iteratively validate JSON values for size, depth, NUL bytes, and NaN/Infinity."""
    try:
        encoded = json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=True,
            separators=(",", ":"),
        ).encode("utf-8")
    except RecursionError as exc:
        raise ValueError(
            f"{field_name} exceeds maximum nesting depth of {max_depth}."
        ) from exc
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be valid JSON.") from exc

    if len(encoded) > max_bytes:
        raise ValueError(f"{field_name} exceeds maximum size of {max_bytes} bytes.")

    stack: list[tuple[Any, int]] = [(value, 0)]

    while stack:
        current, depth = stack.pop()
        if depth > max_depth:
            raise ValueError(
                f"{field_name} exceeds maximum nesting depth of {max_depth}."
            )

        if isinstance(current, str):
            if "\x00" in current:
                raise ValueError(f"{field_name} cannot contain NUL bytes.")
        elif isinstance(current, float):
            if not math.isfinite(current):
                raise ValueError(f"{field_name} cannot contain NaN or Infinity values.")
        elif isinstance(current, dict):
            next_depth = depth + 1
            for key, item in current.items():
                if isinstance(key, str) and "\x00" in key:
                    raise ValueError(f"{field_name} cannot contain NUL bytes.")
                stack.append((item, next_depth))
        elif isinstance(current, (list, tuple)):
            next_depth = depth + 1
            for item in current:
                stack.append((item, next_depth))

    return value
