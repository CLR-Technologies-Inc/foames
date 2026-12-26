"""First cell: the value in the first column of the first row."""

NAME = "first-cell"


def make(dev_items, ctx):
    return lambda item, out_dir: {"answer": item.input["rows"][0][0]}
