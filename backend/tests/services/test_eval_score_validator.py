import pytest

from app.models.constants import MAX_JSON_DEPTH
from app.services.errors import BadRequestError
from app.services.eval_score_validator import (
    validate_eval_schema_definition,
    validate_eval_scores_against_schema,
)


@pytest.mark.parametrize(
    "bad_schema",
    [
        {"$ref": "http://169.254.169.254/latest/meta-data/"},
        {"properties": {"a": {"$dynamicRef": "#foo"}}},
        {"properties": {"a": {"$recursiveRef": "#"}}},
        {"properties": {"a": {"type": "string", "pattern": "(a+)+$"}}},
        {"patternProperties": {"^a": {"type": "number"}}},
        {"type": "decimal"},
        {"type": []},
        {"type": ["number", "bogus"]},
        {"properties": {"a": {"type": "number", "minimum": 1, "maximum": 0}}},
        {
            "properties": {
                "a": {"type": "number", "exclusiveMinimum": 1, "exclusiveMaximum": 1}
            }
        },
        {"properties": {"a": {"type": "string", "minLength": 5, "maxLength": 2}}},
        {"properties": {"a": {"type": "array", "minItems": 3, "maxItems": 1}}},
        {"properties": {"a": {"type": "string", "minLength": True}}},
        {"properties": {"a": {"type": "number", "minimum": "0"}}},
        {"properties": "not-an-object"},
        {"required": ["ok", ""]},
        {"enum": []},
        {"additionalProperties": "yes"},
        {"items": "string"},
        {"uniqueItems": "true"},
    ],
)
def test_validate_eval_schema_definition_rejects_unsafe_or_invalid_schemas(bad_schema):
    with pytest.raises(BadRequestError) as exc_info:
        validate_eval_schema_definition(bad_schema)
    assert exc_info.value.code == "INVALID_EVALUATION_SCHEMA"


def test_validate_eval_schema_definition_rejects_excessive_nesting():
    nested: dict = {"type": "number"}
    for _ in range(MAX_JSON_DEPTH + 1):
        nested = {"type": "object", "properties": {"child": nested}}
    with pytest.raises(BadRequestError) as exc_info:
        validate_eval_schema_definition(nested)
    assert exc_info.value.code == "INVALID_EVALUATION_SCHEMA"


def test_validate_eval_scores_accepts_valid_payload_and_enforces_all_keywords():
    schema = {
        "type": "object",
        "required": ["accuracy", "passed"],
        "additionalProperties": False,
        "properties": {
            "accuracy": {"type": "number", "minimum": 0, "maximum": 1},
            "rank": {"type": "integer", "exclusiveMinimum": 0, "exclusiveMaximum": 10},
            "passed": {"type": "boolean"},
            "label": {
                "type": "string",
                "enum": ["good", "ok", "bad"],
                "minLength": 2,
                "maxLength": 10,
            },
            "note": {"type": ["string", "null"]},
            "kind": {"const": "auto"},
            "tags": {
                "type": "array",
                "minItems": 1,
                "maxItems": 3,
                "uniqueItems": True,
                "items": {"type": "string"},
            },
            "mix": {
                "type": "array",
                "uniqueItems": True,
            },
        },
    }
    validate_eval_schema_definition(schema)
    validate_eval_scores_against_schema(
        {
            "accuracy": 0.95,
            "rank": 5,
            "passed": True,
            "label": "good",
            "note": None,
            "kind": "auto",
            "tags": ["safe", "concise"],
            "mix": [True, 1],
        },
        schema,
    )

    invalid_cases = [
        {"accuracy": 0.9},  # missing required passed
        {"accuracy": "good", "passed": True},  # wrong type
        {"accuracy": True, "passed": True},  # bool is not a number
        {"accuracy": 1.5, "passed": True},  # above maximum
        {"accuracy": 0.5, "passed": True, "rank": True},  # bool is not an integer
        {"accuracy": 0.5, "passed": True, "rank": 0},  # violates exclusiveMinimum
        {"accuracy": 0.5, "passed": True, "rank": 1.5},  # float not integer
        {"accuracy": 0.5, "passed": True, "label": "great"},  # not in enum
        {"accuracy": 0.5, "passed": True, "kind": "manual"},  # const mismatch
        {"accuracy": 0.5, "passed": True, "tags": []},  # minItems
        {"accuracy": 0.5, "passed": True, "tags": ["a", "a"]},  # duplicate
        {"accuracy": 0.5, "passed": True, "mix": [1, 1.0]},  # numeric duplicate
        {"accuracy": 0.5, "passed": True, "acuracy": 0.9},  # additionalProperties false
    ]
    for payload in invalid_cases:
        with pytest.raises(BadRequestError) as exc_info:
            validate_eval_scores_against_schema(payload, schema)
        assert exc_info.value.code == "INVALID_EVAL_SCORES", payload


def test_validate_eval_scores_supports_additional_properties_subschema():
    schema = {
        "type": "object",
        "additionalProperties": {"type": "number", "minimum": 0},
    }
    validate_eval_scores_against_schema({"a": 1, "b": 0.25}, schema)
    with pytest.raises(BadRequestError) as exc_info:
        validate_eval_scores_against_schema({"a": -1}, schema)
    assert exc_info.value.code == "INVALID_EVAL_SCORES"


def test_validate_idempotency_key_rejects_non_ascii_control_chars():
    from app.services.evaluation_service import EvaluationService

    assert EvaluationService._validate_idempotency_key("  run-key-01  ") == "run-key-01"
    for bad in ("bad\u200bkey", "bad\x85key", "مفتاح", "bad\tkey", "   "):
        with pytest.raises(BadRequestError) as exc_info:
            EvaluationService._validate_idempotency_key(bad)
        assert exc_info.value.code == "INVALID_IDEMPOTENCY_KEY", bad
