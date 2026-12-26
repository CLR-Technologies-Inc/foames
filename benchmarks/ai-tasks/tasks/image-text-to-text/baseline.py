"""Dev majority answer: each question gets the answer seen most often for the same question
wording in dev (or the overall dev majority answer for a wording not seen in dev)."""

from foames_ai_tasks.taskkit import most_common

NAME = "dev-majority-answer"


def make(dev_items, ctx):
    by_q = {}
    for it in dev_items:
        by_q.setdefault(it.input["question"], []).append(it.reference["answer"])
    best = {q: most_common(a) for q, a in by_q.items()}
    fallback = most_common([it.reference["answer"] for it in dev_items])
    return lambda item, out_dir: {"answer": best.get(item.input["question"], fallback)}
