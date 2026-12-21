from enum import Enum
from typing import Literal


class UnsetType(Enum):
    """Sentinel enum distinguishing omitted fields from explicit None."""

    TOKEN = "UNSET"


UNSET: Literal[UnsetType.TOKEN] = UnsetType.TOKEN
