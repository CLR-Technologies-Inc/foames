"""Dev majority answer: yes/no questions get the dev majority yes/no answer; count questions
get the dev majority count."""

from foames_ai_tasks.taskkit import most_common

NAME = "dev-majority-answer"


def make(dev_items, ctx):
    by_kind = {}
    for it in dev_items:
        by_kind.setdefault(it.input["question"].startswith("How many"), []).append(it.reference["answer"])
    best = {k: most_common(v) for k, v in by_kind.items()}
    return lambda item, out_dir: {"answer": best[item.input["question"].startswith("How many")]}
