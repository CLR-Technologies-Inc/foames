"""First category: the first candidate in the item's list (the list order is shuffled per item)."""

NAME = "first-category"


def make(dev_items, ctx):
    return lambda item, out_dir: {"category": item.input["categories"][0]["name"]}
