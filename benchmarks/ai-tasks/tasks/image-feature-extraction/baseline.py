"""Random vectors: a random 16-dimensional vector seeded by each photo's bytes, the chance
level of search."""

import zlib
from pathlib import Path

from foames_ai_tasks.synth import Rng

NAME = "random-vectors"


def _vec(path):
    rng = Rng(zlib.crc32(Path(path).read_bytes()))
    return [rng.gauss() for _ in range(16)]


def make(dev_items, ctx):
    def predict(item, out_dir):
        return {"query_embedding": _vec(item.input["query"]), "gallery_embeddings": [_vec(g["image"]) for g in item.input["gallery"]]}

    return predict
