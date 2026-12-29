"""Restricted, zero-dependency JSON Schema validator for evaluation scores.

Supports core JSON Schema validation keywords safely without network access
($ref / $dynamicRef / $recursiveRef are forbidden to prevent SSRF) and without
regex evaluation (pattern / patternProperties are forbidden to prevent ReDoS).
"""

from __future__ import annotations

import json
import math
from typing import Any

from app.models.constants import MAX_JSON_DEPTH
from app.services.errors import BadRequestError

VALID_JSON_TYPES = frozenset(
    {"object", "array", "string", "number", "integer", "boolean", "null"}
)
FORBIDDEN_SCHEMA_KEYWORDS = frozenset(
    {"$ref", "$dynamicRef", "$recursiveRef", "pattern", "patternProperties"}
)


def _is_number(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and (isinstance(value, int) or math.isfinite(value))
    )


def _is_integer(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return math.isfinite(value) and value.is_integer()
    return False


def _matches_type(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    if expected == "integer":
        return _is_integer(value)
    if expected == "number":
        return _is_number(value)
    return False


def _canonical_json(value: Any) -> str:
    # Distinguish bool from int (True vs 1) in uniqueItems comparisons.
    def _tag(item: Any) -> Any:
        if isinstance(item, bool):
            return ("bool", item)
        if _is_number(item):
            if isinstance(item, float) and item.is_integer():
                return ("num", int(item))
            return ("num", item)
        if isinstance(item, dict):
            return ("obj", sorted((k, _tag(v)) for k, v in item.items()))
        if isinstance(item, list):
            return ("arr", [_tag(v) for v in item])
        return ("val", item)

    return json.dumps(_tag(value), separators=(",", ":"), ensure_ascii=False)


def _json_equal(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if _is_number(left) and _is_number(right):
        return bool(left == right)
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(
            _json_equal(left[k], right[k]) for k in left
        )
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            _json_equal(a, b) for a, b in zip(left, right)
        )
    return bool(left == right)


def _validate_non_negative_int(value: Any, path: str, keyword: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise BadRequestError(
            f"Schema '{path}': '{keyword}' must be a non-negative integer.",
            code="INVALID_EVALUATION_SCHEMA",
        )


def validate_eval_schema_definition(schema: dict[str, Any]) -> None:
    """Validate an evaluation schema definition iteratively against safety bounds."""
    if not isinstance(schema, dict):
        raise BadRequestError(
            "Evaluation schema fields must be a JSON object.",
            code="INVALID_EVALUATION_SCHEMA",
        )

    stack: list[tuple[dict[str, Any], str, int]] = [(schema, "$", 1)]
    while stack:
        node, path, depth = stack.pop()
        if depth > MAX_JSON_DEPTH:
            raise BadRequestError(
                f"Evaluation schema exceeds maximum nesting depth ({MAX_JSON_DEPTH}).",
                code="INVALID_EVALUATION_SCHEMA",
            )

        for forbidden in FORBIDDEN_SCHEMA_KEYWORDS:
            if forbidden in node:
                raise BadRequestError(
                    f"Schema '{path}': keyword '{forbidden}' is not supported for security reasons.",
                    code="INVALID_EVALUATION_SCHEMA",
                )

        if "type" in node:
            raw_type = node["type"]
            if isinstance(raw_type, str):
                if raw_type not in VALID_JSON_TYPES:
                    raise BadRequestError(
                        f"Schema '{path}': invalid type '{raw_type}'.",
                        code="INVALID_EVALUATION_SCHEMA",
                    )
            elif isinstance(raw_type, list) and raw_type:
                if any(
                    not isinstance(item, str) or item not in VALID_JSON_TYPES
                    for item in raw_type
                ):
                    raise BadRequestError(
                        f"Schema '{path}': 'type' array must contain valid JSON Schema types.",
                        code="INVALID_EVALUATION_SCHEMA",
                    )
            else:
                raise BadRequestError(
                    f"Schema '{path}': 'type' must be a valid type string or non-empty array.",
                    code="INVALID_EVALUATION_SCHEMA",
                )

        for bound_key in (
            "minimum",
            "maximum",
            "exclusiveMinimum",
            "exclusiveMaximum",
        ):
            if bound_key in node and not _is_number(node[bound_key]):
                raise BadRequestError(
                    f"Schema '{path}': '{bound_key}' must be a finite number.",
                    code="INVALID_EVALUATION_SCHEMA",
                )
        if (
            "minimum" in node
            and "maximum" in node
            and node["minimum"] > node["maximum"]
        ):
            raise BadRequestError(
                f"Schema '{path}': 'minimum' cannot exceed 'maximum'.",
                code="INVALID_EVALUATION_SCHEMA",
            )
        if (
            "exclusiveMinimum" in node
            and "exclusiveMaximum" in node
            and node["exclusiveMinimum"] >= node["exclusiveMaximum"]
        ):
            raise BadRequestError(
                f"Schema '{path}': 'exclusiveMinimum' must be less than 'exclusiveMaximum'.",
                code="INVALID_EVALUATION_SCHEMA",
            )

        for len_key in ("minLength", "maxLength", "minItems", "maxItems"):
            if len_key in node:
                _validate_non_negative_int(node[len_key], path, len_key)
        if (
            "minLength" in node
            and "maxLength" in node
            and node["minLength"] > node["maxLength"]
        ):
            raise BadRequestError(
                f"Schema '{path}': 'minLength' cannot exceed 'maxLength'.",
                code="INVALID_EVALUATION_SCHEMA",
            )
        if (
            "minItems" in node
            and "maxItems" in node
            and node["minItems"] > node["maxItems"]
        ):
            raise BadRequestError(
                f"Schema '{path}': 'minItems' cannot exceed 'maxItems'.",
                code="INVALID_EVALUATION_SCHEMA",
            )

        if "uniqueItems" in node and not isinstance(node["uniqueItems"], bool):
            raise BadRequestError(
                f"Schema '{path}': 'uniqueItems' must be a boolean.",
                code="INVALID_EVALUATION_SCHEMA",
            )

        if "enum" in node:
            enum_values = node["enum"]
            if not isinstance(enum_values, list) or not enum_values:
                raise BadRequestError(
                    f"Schema '{path}': 'enum' must be a non-empty array.",
                    code="INVALID_EVALUATION_SCHEMA",
                )

        if "required" in node:
            required = node["required"]
            if not isinstance(required, list) or any(
                not isinstance(item, str) or not item for item in required
            ):
                raise BadRequestError(
                    f"Schema '{path}': 'required' must be an array of non-empty strings.",
                    code="INVALID_EVALUATION_SCHEMA",
                )

        if "properties" in node:
            props = node["properties"]
            if not isinstance(props, dict):
                raise BadRequestError(
                    f"Schema '{path}': 'properties' must be an object.",
                    code="INVALID_EVALUATION_SCHEMA",
                )
            for prop_name, prop_schema in props.items():
                if not isinstance(prop_schema, dict):
                    raise BadRequestError(
                        f"Schema '{path}.properties.{prop_name}' must be an object.",
                        code="INVALID_EVALUATION_SCHEMA",
                    )
                stack.append((prop_schema, f"{path}.properties.{prop_name}", depth + 1))

        if "additionalProperties" in node:
            additional = node["additionalProperties"]
            if isinstance(additional, bool):
                pass
            elif isinstance(additional, dict):
                stack.append((additional, f"{path}.additionalProperties", depth + 1))
            else:
                raise BadRequestError(
                    f"Schema '{path}': 'additionalProperties' must be a boolean or object.",
                    code="INVALID_EVALUATION_SCHEMA",
                )

        if "items" in node:
            items = node["items"]
            if not isinstance(items, dict):
                raise BadRequestError(
                    f"Schema '{path}': 'items' must be an object.",
                    code="INVALID_EVALUATION_SCHEMA",
                )
            stack.append((items, f"{path}.items", depth + 1))


def validate_eval_scores_against_schema(
    scores: dict[str, Any],
    schema: dict[str, Any],
) -> None:
    """Validate eval_scores against a restricted evaluation schema definition."""
    if not isinstance(scores, dict):
        raise BadRequestError(
            "Evaluation scores must be a JSON object.",
            code="INVALID_EVAL_SCORES",
        )
    if not isinstance(schema, dict):
        raise BadRequestError(
            "Evaluation schema fields must be a JSON object.",
            code="INVALID_EVALUATION_SCHEMA",
        )

    stack: list[tuple[Any, dict[str, Any], str, int]] = [(scores, schema, "$", 1)]
    while stack:
        value, node, path, depth = stack.pop()
        if depth > MAX_JSON_DEPTH:
            raise BadRequestError(
                f"Evaluation scores at '{path}' exceed maximum nesting depth ({MAX_JSON_DEPTH}).",
                code="INVALID_EVAL_SCORES",
            )

        for forbidden in FORBIDDEN_SCHEMA_KEYWORDS:
            if forbidden in node:
                raise BadRequestError(
                    f"Schema keyword '{forbidden}' is not supported for evaluation validation.",
                    code="INVALID_EVALUATION_SCHEMA",
                )

        if "type" in node:
            raw_type = node["type"]
            allowed = [raw_type] if isinstance(raw_type, str) else raw_type
            if not isinstance(allowed, list) or not any(
                isinstance(expected, str) and _matches_type(value, expected)
                for expected in allowed
            ):
                raise BadRequestError(
                    f"eval_scores field '{path}' must match type {allowed}.",
                    code="INVALID_EVAL_SCORES",
                )

        if "const" in node and not _json_equal(value, node["const"]):
            raise BadRequestError(
                f"eval_scores field '{path}' must equal {node['const']!r}.",
                code="INVALID_EVAL_SCORES",
            )

        if "enum" in node and isinstance(node["enum"], list):
            if not any(_json_equal(value, option) for option in node["enum"]):
                raise BadRequestError(
                    f"eval_scores field '{path}' must be one of {node['enum']!r}.",
                    code="INVALID_EVAL_SCORES",
                )

        if _is_number(value):
            if "minimum" in node and value < node["minimum"]:
                raise BadRequestError(
                    f"eval_scores field '{path}' must be >= {node['minimum']}.",
                    code="INVALID_EVAL_SCORES",
                )
            if "maximum" in node and value > node["maximum"]:
                raise BadRequestError(
                    f"eval_scores field '{path}' must be <= {node['maximum']}.",
                    code="INVALID_EVAL_SCORES",
                )
            if "exclusiveMinimum" in node and value <= node["exclusiveMinimum"]:
                raise BadRequestError(
                    f"eval_scores field '{path}' must be > {node['exclusiveMinimum']}.",
                    code="INVALID_EVAL_SCORES",
                )
            if "exclusiveMaximum" in node and value >= node["exclusiveMaximum"]:
                raise BadRequestError(
                    f"eval_scores field '{path}' must be < {node['exclusiveMaximum']}.",
                    code="INVALID_EVAL_SCORES",
                )

        if isinstance(value, str):
            if "minLength" in node and len(value) < node["minLength"]:
                raise BadRequestError(
                    f"eval_scores field '{path}' length must be >= {node['minLength']}.",
                    code="INVALID_EVAL_SCORES",
                )
            if "maxLength" in node and len(value) > node["maxLength"]:
                raise BadRequestError(
                    f"eval_scores field '{path}' length must be <= {node['maxLength']}.",
                    code="INVALID_EVAL_SCORES",
                )

        if isinstance(value, list):
            if "minItems" in node and len(value) < node["minItems"]:
                raise BadRequestError(
                    f"eval_scores field '{path}' must have at least {node['minItems']} items.",
                    code="INVALID_EVAL_SCORES",
                )
            if "maxItems" in node and len(value) > node["maxItems"]:
                raise BadRequestError(
                    f"eval_scores field '{path}' must have at most {node['maxItems']} items.",
                    code="INVALID_EVAL_SCORES",
                )
            if node.get("uniqueItems") is True:
                seen: set[str] = set()
                for item in value:
                    key = _canonical_json(item)
                    if key in seen:
                        raise BadRequestError(
                            f"eval_scores field '{path}' items must be unique.",
                            code="INVALID_EVAL_SCORES",
                        )
                    seen.add(key)
            if "items" in node and isinstance(node["items"], dict):
                item_schema = node["items"]
                for idx, item in enumerate(value):
                    stack.append((item, item_schema, f"{path}[{idx}]", depth + 1))

        if isinstance(value, dict):
            required = node.get("required")
            if isinstance(required, list):
                for req_key in required:
                    if req_key not in value:
                        raise BadRequestError(
                            f"eval_scores field '{path}.{req_key}' is required.",
                            code="INVALID_EVAL_SCORES",
                        )
            properties = (
                node["properties"] if isinstance(node.get("properties"), dict) else {}
            )
            additional = node.get("additionalProperties", True)
            for key, item_val in value.items():
                child_path = f"{path}.{key}"
                if key in properties and isinstance(properties[key], dict):
                    stack.append((item_val, properties[key], child_path, depth + 1))
                elif additional is False:
                    raise BadRequestError(
                        f"eval_scores field '{child_path}' is not allowed by schema.",
                        code="INVALID_EVAL_SCORES",
                    )
                elif isinstance(additional, dict):
                    stack.append((item_val, additional, child_path, depth + 1))
