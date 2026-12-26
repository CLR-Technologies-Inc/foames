"""Seasonal naive: repeat the last seven days of history."""

NAME = "seasonal-naive"


def make(dev_items, ctx):
    def predict(item, out_dir):
        h = item.input["history"]
        last = h[-7:]
        return {"forecast": [float(last[i % 7]) for i in range(item.input["horizon"])]}

    return predict
