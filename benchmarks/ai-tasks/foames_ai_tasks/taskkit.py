"""Small helpers shared by the task scorers, baselines and generators."""

from __future__ import annotations

from collections import Counter
from typing import Any

from foames_ai_tasks import metrics as M
from foames_ai_tasks.task import Item


def item(id: str, input: dict, reference: Any, group: str = "g", split: str = "test", **meta) -> Item:
    return Item(id=id, split=split, group=group, input=input, reference=reference, meta=meta)


def example(name: str, kind: str, items: list[Item], outputs: list, expect: dict | None = None, **extra) -> dict:
    assert kind in ("correct", "incorrect", "malformed")
    return {"name": name, "kind": kind, "items": items, "outputs": outputs, "expect": expect or {}, **extra}


def most_common(values: list) -> Any:
    """The most frequent value; ties go to the value that sorts first, so the choice is fixed."""
    counts = Counter(values)
    best = max(counts.values())
    return sorted((v for v, c in counts.items() if c == best), key=str)[0]


def label_metrics(stats: list[dict], labels: list | None = None) -> dict:
    preds = [s["pred"] for s in stats]
    refs = [s["ref"] for s in stats]
    return {"macro_f1": M.macro_f1(preds, refs, labels), "accuracy": M.accuracy(preds, refs)}


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def items_from(rows: list[dict], split: str) -> list[Item]:
    return [Item(r["id"], split, r["group"], r["input"], r["reference"], r.get("meta") or {}) for r in rows]
