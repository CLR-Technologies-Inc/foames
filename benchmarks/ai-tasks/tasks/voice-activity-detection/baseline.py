"""All speech: the whole recording is marked as one speech segment."""

NAME = "all-speech"


def make(dev_items, ctx):
    return lambda item, out_dir: {"segments": [[0.0, item.input["duration_s"]]]}
