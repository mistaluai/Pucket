"""Pure-Python validation and domain constants shared across layers."""

from typing import Literal

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128

SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
SLUG_MAX_LENGTH = 100
RESERVED_LABEL_NAMES = frozenset({"latest"})

VALID_RUN_SOURCES = frozenset({"playground", "sdk"})
VALID_RUN_STATUSES = frozenset({"success", "error", "timeout"})

MAX_REQUEST_BODY_BYTES = 1_048_576  # 1 MiB
MAX_TEMPLATE_LENGTH = 100_000
MAX_JSON_DEPTH = 20
MAX_CONFIG_BYTES = 32_768  # 32 KiB
MAX_SCHEMA_FIELDS_BYTES = 65_536  # 64 KiB
MAX_EVAL_SCORES_BYTES = 32_768  # 32 KiB
MAX_INPUT_VARIABLES_BYTES = 262_144  # 256 KiB
MAX_RAW_OUTPUT_BYTES = 524_288  # 512 KiB
MAX_EXPERIMENT_VARIANTS = 10
PG_INTEGER_MAX = 2_147_483_647
PG_BIGINT_MAX = 9_223_372_036_854_775_807
MAX_PAGE_NUMBER = 100_000
MAX_PROMPT_LABELS = 20
MAX_DIFF_LINES = 10_000
MAX_EMAIL_LENGTH = 254
MAX_FULL_NAME_LENGTH = 200
MAX_EVAL_SCORE_MAGNITUDE = 10**100


ARGON2_MAX_CONCURRENCY = 4


ActorType = Literal["user", "api_key", "agent", "worker"]
VALID_ACTOR_TYPES = frozenset({"user", "api_key", "agent", "worker"})
