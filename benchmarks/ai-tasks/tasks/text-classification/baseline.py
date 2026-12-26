"""Majority class: every note gets the reason most frequent in the dev split."""

from foames_ai_tasks.taskkit import most_common

NAME = "majority-class"


def make(dev_items, ctx):
    label = most_common([i.reference for i in dev_items])
    return lambda item, out_dir: {"label": label}
