"""Token Jaccard: the share of lower-cased words the two reports have in common."""

NAME = "token-jaccard"


def make(dev_items, ctx):
    def predict(item, out_dir):
        a = set(item.input["text_a"].lower().replace(",", " ").replace(":", " ").split())
        b = set(item.input["text_b"].lower().replace(",", " ").replace(":", " ").split())
        return {"score": len(a & b) / len(a | b) if a | b else 0.0}

    return predict
