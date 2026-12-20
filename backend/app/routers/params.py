from typing import Annotated

from fastapi import Path
from pydantic import AfterValidator

from models.constants import SLUG_MAX_LENGTH, SLUG_PATTERN
from schemas.prompts import reject_reserved_label_name

SlugPath = Annotated[
    str,
    Path(..., min_length=1, max_length=SLUG_MAX_LENGTH, pattern=SLUG_PATTERN),
]
LabelPath = Annotated[
    str,
    Path(..., min_length=1, max_length=SLUG_MAX_LENGTH, pattern=SLUG_PATTERN),
    AfterValidator(reject_reserved_label_name),
]
