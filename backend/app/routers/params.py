from typing import Annotated

from fastapi import Path, Query
from pydantic import AfterValidator

from models.constants import SLUG_MAX_LENGTH, SLUG_PATTERN
from schemas.prompts import reject_reserved_label_name
from schemas.hygiene import reject_nul_bytes

SlugPath = Annotated[
    str,
    Path(..., min_length=1, max_length=SLUG_MAX_LENGTH, pattern=SLUG_PATTERN),
]
LabelPath = Annotated[
    str,
    Path(..., min_length=1, max_length=SLUG_MAX_LENGTH, pattern=SLUG_PATTERN),
    AfterValidator(reject_reserved_label_name),
]


def _validate_compare_ref(value: str) -> str:
    reject_nul_bytes(value, "Reference")
    if not value.strip():
        raise ValueError("Reference cannot be blank.")
    return value


CompareRefQuery = Annotated[
    str,
    Query(
        ...,
        min_length=1,
        max_length=SLUG_MAX_LENGTH,
        description="Version number, label, or 'latest'",
    ),
    AfterValidator(_validate_compare_ref),
]
