"""Shared opaque cursor codec for deterministic keyset pagination."""

from __future__ import annotations

import base64
import json
from datetime import datetime
from uuid import UUID


def encode_cursor(timestamp: datetime, row_id: UUID) -> str:
    """Encode a timezone-aware (timestamp, id) pair as an unpadded base64url token."""
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("Cursor timestamp must be timezone-aware.")
    raw = json.dumps([timestamp.isoformat(), str(row_id)]).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    """Decode and validate an opaque pagination cursor."""
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        if not isinstance(payload, list) or len(payload) != 2:
            raise ValueError("Invalid cursor payload.")
        raw_ts, raw_id = payload
        if not isinstance(raw_ts, str) or not isinstance(raw_id, str):
            raise ValueError("Invalid cursor types.")
        timestamp = datetime.fromisoformat(raw_ts)
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError("Cursor timestamp must be timezone-aware.")
        return timestamp, UUID(raw_id)
    except (ValueError, TypeError) as exc:
        raise ValueError("Invalid pagination cursor.") from exc
