"""Dev majority answer: if most dev clips have no skipped step, answer none; otherwise name the
instruction position skipped most often in dev."""

from foames_ai_tasks.taskkit import most_common

NAME = "dev-majority-answer"


def make(dev_items, ctx):
    positions = [it.input["steps"].index(it.reference["answer"]) if it.reference["answer"] != "none" else -1 for it in dev_items]
    pos = most_common(positions)
    return lambda item, out_dir: {"answer": "none" if pos == -1 else item.input["steps"][pos]}
