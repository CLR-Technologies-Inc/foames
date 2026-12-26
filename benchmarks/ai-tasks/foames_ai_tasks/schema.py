"""A small JSON Schema validator for task input and output schemas.

Task schemas use a subset of JSON Schema (draft 2020-12 keywords): ``type`` (one name or a
list), ``properties``, ``required``, ``additionalProperties`` (boolean), ``items``,
``minItems``, ``maxItems``, ``enum``, ``const``, ``minimum``, ``maximum``, ``minLength``,
``maxLength``, ``pattern``, ``format`` and ``description``. ``format: path`` marks a string that
names a file (a media input or a generated output); the runner resolves those paths.

``validate`` returns a list of error strings, empty when the value conforms, so a malformed
prediction is reported with every problem at once instead of failing on the first.
"""

from __future__ import annotations

import math
import re
from typing import Any

KEYWORDS = {
    "type",
    "properties",
    "required",
    "additionalProperties",
    "items",
    "minItems",
    "maxItems",
    "enum",
    "const",
    "minimum",
    "maximum",
    "minLength",
    "maxLength",
    "pattern",
    "format",
    "description",
    "title",
}
TYPES = {"object", "array", "string", "number", "integer", "boolean", "null"}


def _is_type(value: Any, name: str) -> bool:
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    if name == "string":
        return isinstance(value, str)
    if name == "boolean":
        return isinstance(value, bool)
    if name == "null":
        return value is None
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and not (isinstance(value, float) and (math.isnan(value) or math.isinf(value)))
        )
    raise ValueError(f"unknown type {name!r}")


def check_schema(schema: Any, where: str = "schema") -> list[str]:
    """Check that a schema uses only the supported keywords and types."""
    errors: list[str] = []
    if not isinstance(schema, dict):
        return [f"{where}: a schema must be a mapping"]
    for key in schema:
        if key not in KEYWORDS:
            errors.append(f"{where}: unsupported keyword {key!r}")
    types = schema.get("type")
    if types is not None:
        for name in types if isinstance(types, list) else [types]:
            if name not in TYPES:
                errors.append(f"{where}: unknown type {name!r}")
    for name, sub in (schema.get("properties") or {}).items():
        errors += check_schema(sub, f"{where}.properties.{name}")
    if "items" in schema:
        errors += check_schema(schema["items"], f"{where}.items")
    for name in schema.get("required") or []:
        if name not in (schema.get("properties") or {}):
            errors.append(f"{where}: required property {name!r} is not described")
    if "pattern" in schema:
        try:
            re.compile(schema["pattern"])
        except re.error as exc:
            errors.append(f"{where}: bad pattern: {exc}")
    return errors


def validate(value: Any, schema: dict, where: str = "$") -> list[str]:
    """Return the ways ``value`` departs from ``schema`` (empty when it conforms)."""
    errors: list[str] = []
    types = schema.get("type")
    if types is not None:
        names = types if isinstance(types, list) else [types]
        if not any(_is_type(value, n) for n in names):
            return [f"{where}: expected {' or '.join(names)}, got {type(value).__name__}"]
    if "const" in schema and value != schema["const"]:
        errors.append(f"{where}: must be {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{where}: {value!r} is not one of {schema['enum']!r}")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{where}: shorter than {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{where}: longer than {schema['maxLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append(f"{where}: does not match {schema['pattern']!r}")
    if _is_type(value, "number"):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{where}: below minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{where}: above maximum {schema['maximum']}")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{where}: fewer than {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{where}: more than {schema['maxItems']} items")
        if "items" in schema:
            for i, item in enumerate(value):
                errors += validate(item, schema["items"], f"{where}[{i}]")
                if len(errors) > 20:
                    return errors
    if isinstance(value, dict):
        props = schema.get("properties") or {}
        for name in schema.get("required") or []:
            if name not in value:
                errors.append(f"{where}: missing required property {name!r}")
        for name, item in value.items():
            if name in props:
                errors += validate(item, props[name], f"{where}.{name}")
            elif schema.get("additionalProperties") is False:
                errors.append(f"{where}: unexpected property {name!r}")
    return errors


def path_fields(schema: dict, prefix: tuple = ()) -> list[tuple]:
    """Locations (tuples of keys, with '*' for array items) of ``format: path`` strings."""
    found: list[tuple] = []
    if schema.get("format") == "path":
        found.append(prefix)
    for name, sub in (schema.get("properties") or {}).items():
        found += path_fields(sub, (*prefix, name))
    if "items" in schema:
        found += path_fields(schema["items"], (*prefix, "*"))
    return found


def map_paths(value: Any, locations: list[tuple], fn) -> Any:
    """Return a copy of ``value`` with ``fn`` applied to the strings at ``locations``."""

    def walk(v: Any, loc: tuple) -> Any:
        if not loc:
            return fn(v) if isinstance(v, str) else v
        head, rest = loc[0], loc[1:]
        if head == "*" and isinstance(v, list):
            return [walk(x, rest) for x in v]
        if isinstance(v, dict) and head in v:
            out = dict(v)
            out[head] = walk(v[head], rest)
            return out
        return v

    out = value
    for loc in locations:
        out = walk(out, loc)
    return out
