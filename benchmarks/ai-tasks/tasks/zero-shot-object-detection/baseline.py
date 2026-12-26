"""Whole-image box: one box covering the photo for every queried type, score 0.5."""

NAME = "whole-image-box"


def make(dev_items, ctx):
    return lambda item, out_dir: {"detections": [{"label": label, "box": [0, 0, 64, 64], "score": 0.5} for label in item.input["labels"]]}
