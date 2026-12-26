"""Random vectors: a seeded random 16-dimensional vector per text, the chance level of search."""

import zlib

from foames_ai_tasks.synth import Rng

NAME = "random-vectors"


def _vec(text):
    rng = Rng(zlib.crc32(text.encode()))
    return [rng.gauss() for _ in range(16)]


def make(dev_items, ctx):
    def predict(item, out_dir):
        return {"query_embedding": _vec(item.input["query"]), "passage_embeddings": [_vec(p["text"]) for p in item.input["passages"]]}

    return predict
