"""Dev most common answer: for each question, the answer seen most often for it in dev."""

from foames_ai_tasks.taskkit import most_common

NAME = "dev-most-common-answer"


def make(dev_items, ctx):
    by_q = {}
    for it in dev_items:
        by_q.setdefault(it.input["question"], []).append(it.reference["answers"][0])
    best = {q: most_common(a) for q, a in by_q.items()}
    fallback = most_common([it.reference["answers"][0] for it in dev_items])
    return lambda item, out_dir: {"answer": best.get(item.input["question"], fallback)}
