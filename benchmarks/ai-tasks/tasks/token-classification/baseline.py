"""All outside: every token tagged O. Recall is zero; the baseline marks the floor."""

NAME = "all-outside"


def make(dev_items, ctx):
    return lambda item, out_dir: {"tags": ["O"] * len(item.input["tokens"])}
