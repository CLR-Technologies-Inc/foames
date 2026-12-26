"""Degree: candidates ranked by how many known links of the query's relation point at them
(preferential attachment), ties by id."""

NAME = "degree"


def make(dev_items, ctx):
    def predict(item, out_dir):
        rel = item.input["query"]["relation"]
        deg = {}
        for h, r, t in item.input["edges"]:
            if r == rel:
                deg[t] = deg.get(t, 0) + 1
        return {"ranking": sorted(item.input["candidates"], key=lambda c: (-deg.get(c, 0), c))}

    return predict
