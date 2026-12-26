"""The result format: one JSON document per run.

``RESULT_SCHEMA`` is checked on every result the suite writes, and by ``report`` on every result
it reads. docs/results-format.md describes each field.
"""

from __future__ import annotations

import json
from pathlib import Path

from foames_ai_tasks import schema as jsonschema
from foames_ai_tasks.task import NOTICE

RESULT_FORMAT = "foames-ai-tasks/result/1"

_SCORE = {
    "type": "object",
    "required": ["metric", "value", "ci95", "higher_is_better", "source"],
    "properties": {
        "metric": {"type": "string"},
        "value": {"type": ["number", "null"]},
        "ci95": {"type": ["array", "null"], "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
        "higher_is_better": {"type": "boolean"},
        "source": {"type": "string", "enum": ["automatic", "human", "model_judge", "not_measured"]},
    },
}
_NAMED = {"type": "object", "required": ["name", "revision"], "properties": {"name": {"type": "string"}, "revision": {"type": "string"}}}

RESULT_SCHEMA = {
    "type": "object",
    "required": [
        "format",
        "task",
        "dataset",
        "model",
        "adapter",
        "settings",
        "seed",
        "hardware",
        "scores",
        "baseline",
        "latency_ms",
        "peak_memory_mb",
        "cost_usd",
        "failures",
        "date",
        "publishable",
        "notice",
    ],
    "properties": {
        "format": {"type": "string", "const": RESULT_FORMAT},
        "task": {
            "type": "object",
            "required": ["id", "version", "family", "kind", "scoring"],
            "properties": {
                "id": {"type": "string"},
                "version": {"type": "string"},
                "family": {"type": "string"},
                "kind": {"type": "string"},
                "scoring": {"type": "string"},
            },
        },
        "dataset": {
            "type": "object",
            "required": ["id", "version", "sha256", "manifest_sha256_match", "split", "items", "license"],
            "properties": {
                "id": {"type": "string"},
                "version": {"type": "string"},
                "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                "manifest_sha256_match": {"type": "boolean"},
                "split": {"type": "string", "enum": ["dev", "test"]},
                "items": {"type": "integer", "minimum": 1},
                "voice": {"type": ["string", "null"]},
                "license": {"type": "string"},
                "source": {"type": "object", "description": "The manifest's source block: type, description, and url for public data."},
            },
        },
        "model": _NAMED,
        "adapter": {"type": "object", "required": ["spec", "version"], "properties": {"spec": {"type": "string"}, "version": {"type": "string"}}},
        "judges": {"type": "object"},
        "settings": {"type": "object"},
        "seed": {"type": "integer"},
        "hardware": {"type": "object"},
        "scores": {
            "type": "object",
            "required": ["primary", "secondary"],
            "properties": {"primary": _SCORE, "secondary": {"type": "array", "items": _SCORE}},
        },
        "extra": {"type": "object"},
        "baseline": {
            "type": "object",
            "required": ["name", "primary", "secondary", "failures"],
            "properties": {
                "name": {"type": "string"},
                "primary": _SCORE,
                "secondary": {"type": "array", "items": _SCORE},
                "failures": {"type": "integer", "minimum": 0},
            },
        },
        "latency_ms": {
            "type": "object",
            "required": ["median", "p95", "calls"],
            "properties": {"median": {"type": ["number", "null"]}, "p95": {"type": ["number", "null"]}, "calls": {"type": "integer"}},
        },
        "peak_memory_mb": {
            "type": "object",
            "required": ["value", "method"],
            "properties": {"value": {"type": ["number", "null"]}, "method": {"type": "string"}},
        },
        "cost_usd": {
            "type": "object",
            "required": ["value", "known"],
            "properties": {"value": {"type": ["number", "null"]}, "known": {"type": "boolean"}},
        },
        "failures": {
            "type": "object",
            "required": ["count", "refused", "malformed", "error", "items"],
            "properties": {
                "count": {"type": "integer", "minimum": 0},
                "refused": {"type": "integer", "minimum": 0},
                "malformed": {"type": "integer", "minimum": 0},
                "error": {"type": "integer", "minimum": 0},
                "judge": {"type": "integer", "minimum": 0},
                "items": {"type": "array", "items": {"type": "string"}},
            },
        },
        "date": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}T"},
        "publishable": {"type": "boolean"},
        "unpublishable_reasons": {"type": "array", "items": {"type": "string"}},
        "notice": {"type": "string", "const": NOTICE},
    },
}


def check_result(result: dict) -> list[str]:
    return jsonschema.validate(result, RESULT_SCHEMA)


def write_result(path: Path, result: dict) -> None:
    errors = check_result(result)
    if errors:
        raise ValueError("result does not match the result format: " + "; ".join(errors[:5]))
    path.write_text(json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def read_result(path: Path) -> dict:
    result = json.loads(Path(path).read_text(encoding="utf-8"))
    errors = check_result(result)
    if errors:
        raise ValueError(f"{path}: " + "; ".join(errors[:5]))
    return result
