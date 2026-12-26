"""First label: every photo gets the first candidate name (the list is in alphabetical order)."""

NAME = "first-label"


def make(dev_items, ctx):
    return lambda item, out_dir: {"label": item.input["labels"][0]}
