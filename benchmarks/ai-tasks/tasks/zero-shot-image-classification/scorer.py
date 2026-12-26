"""Macro F1 over the test part types; accuracy as the secondary metric."""

from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, label_metrics

METRICS = {
    "macro_f1": {"higher_is_better": True, "description": "Unweighted mean of per-type F1 over the candidate types."},
    "accuracy": {"higher_is_better": True, "description": "Share of photos given the right type."},
}


def check(pred, item, ctx):
    if pred["label"] not in item.input["labels"]:
        raise Malformed(f"label {pred['label']!r} is not one of the candidates")
    return pred


def item_stats(pred, item, ctx):
    return {"pred": None if pred is None else pred["label"], "ref": item.reference}


def aggregate(stats, items, ctx):
    return label_metrics(stats, items[0].input["labels"] if items else None)


def oracle(item, out_dir, ctx):
    return {"label": item.reference}


def examples(ctx):
    labels = ["flange", "plate", "pulley"]
    items = [item(f"x{i}", {"image": "x.png", "labels": labels}, r) for i, r in enumerate(["flange", "plate", "pulley"])]
    return [
        example("all correct", "correct", items, [{"label": i.reference} for i in items], {"macro_f1": 1.0, "accuracy": 1.0}),
        # flange F1 1, plate: tp1 fp1 -> 2/3, pulley 0.
        example("pulley called plate", "incorrect", items, [{"label": "flange"}, {"label": "plate"}, {"label": "plate"}], {"macro_f1": (1 + 2 / 3 + 0) / 3, "accuracy": 2 / 3}),
        example("type not among the candidates", "malformed", items[:1], [{"label": "washer"}], {"macro_f1": 0.0}),
    ]
