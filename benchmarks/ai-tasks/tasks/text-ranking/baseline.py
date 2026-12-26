"""Keep the search order: the results exactly as the keyword search returned them."""

NAME = "keep-search-order"


def make(dev_items, ctx):
    return lambda item, out_dir: {"ranking": [r["id"] for r in item.input["results"]]}
