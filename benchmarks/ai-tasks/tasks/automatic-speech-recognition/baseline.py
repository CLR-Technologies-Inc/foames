"""Empty transcript: every recording is transcribed as nothing (WER 1)."""

NAME = "empty-transcript"


def make(dev_items, ctx):
    return lambda item, out_dir: {"text": ""}
