"""Manual order: the pages are returned in the order they appear in the manual."""

NAME = "manual-order"


def make(dev_items, ctx):
    return lambda item, out_dir: {"ranking": [p["id"] for p in item.input["pages"]]}
