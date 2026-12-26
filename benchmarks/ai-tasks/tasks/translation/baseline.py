"""Copy source: the English sentence unchanged."""

NAME = "copy-source"


def make(dev_items, ctx):
    return lambda item, out_dir: {"translation": item.input["text"]}
