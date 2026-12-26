"""Frequent terms: the five masked terms most frequent in the dev split, for every item."""

from collections import Counter

NAME = "frequent-terms"


def make(dev_items, ctx):
    counts = Counter(i.reference["term"] for i in dev_items)
    top = [t for t, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:5]]
    return lambda item, out_dir: {"candidates": list(top)}
