"""Answer accuracy: numbers match within 0.01 (or 0.1 % of the value), text after normalisation."""

from foames_ai_tasks import metrics as M
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {"answer_accuracy": {"higher_is_better": True, "description": "Share of questions answered correctly."}}


def _as_number(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", "").replace("%", "").strip())
    except ValueError:
        return None


def correct(pred, ref) -> bool:
    if pred is None:
        return False
    if isinstance(ref, (int, float)):
        p = _as_number(pred)
        return p is not None and abs(p - ref) <= max(0.01, abs(ref) * 0.001)
    return M.normalize_answer(str(pred)) == M.normalize_answer(str(ref))


def item_stats(pred, item, ctx):
    return {"ok": float(correct(None if pred is None else pred["answer"], item.reference["answer"]))}


def aggregate(stats, items, ctx):
    return {"answer_accuracy": mean([s["ok"] for s in stats])}


def oracle(item, out_dir, ctx):
    return {"answer": item.reference["answer"]}


def examples(ctx):
    table = {"columns": ["machine", "good"], "rows": [["CNC-01", 10], ["CNC-02", 20]], "question": "q"}
    a = item("x1", table, {"answer": 30})
    b = item("x2", table, {"answer": "CNC-02"})
    return [
        example("number and id", "correct", [a, b], [{"answer": 30}, {"answer": "cnc-02"}], {"answer_accuracy": 1.0}),
        example("number as text", "correct", [a], [{"answer": "30.0"}], {"answer_accuracy": 1.0}),
        example("wrong machine", "incorrect", [a, b], [{"answer": 30}, {"answer": "CNC-01"}], {"answer_accuracy": 0.5}),
        example("answer as list", "malformed", [a], [{"answer": [30]}], {"answer_accuracy": 0.0}),
    ]
