"""ANLS (threshold 0.5) over the accepted answers; exact match after normalisation."""

from foames_ai_tasks import metrics as M
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
    "anls": {"higher_is_better": True, "description": "Average normalised Levenshtein similarity, 0 below 0.5, best over accepted answers."},
    "exact_match": {"higher_is_better": True, "description": "Share of answers equal to an accepted answer (case and spacing ignored)."},
}


def _norm(text):
    return " ".join(text.lower().split())


def item_stats(pred, item, ctx):
    answers = item.reference["answers"]
    got = None if pred is None else pred["answer"]
    return {"anls": M.anls(got, answers), "em": 1.0 if got is not None and _norm(got) in {_norm(a) for a in answers} else 0.0}


def aggregate(stats, items, ctx):
    return {"anls": mean([s["anls"] for s in stats]), "exact_match": mean([s["em"] for s in stats])}


def oracle(item, out_dir, ctx):
    return {"answer": item.reference["answers"][0]}


def examples(ctx):
    it = item("x1", {"image": "x.png", "question": "What is the heat number?"}, {"answers": ["H7Q2214"], "field": "heat"})
    return [
        example("exact, lower case", "correct", [it], [{"answer": "h7q2214"}], {"anls": 1.0, "exact_match": 1.0}),
        # one substitution in 7 characters: 1 - 1/7
        example("one character misread", "incorrect", [it], [{"answer": "H7O2214"}], {"anls": 1 - 1 / 7, "exact_match": 0.0}),
        example("answer is a number, not a string", "malformed", [it], [{"answer": 7214}], {"anls": 0.0, "exact_match": 0.0}),
    ]
