"""Dev mean depth: every photo gets the pixel-wise mean of the dev depth maps."""

NAME = "dev-mean-depth"


def make(dev_items, ctx):
    maps = [i.reference["depth"] for i in dev_items]
    rows, cols = len(maps[0]), len(maps[0][0])
    avg = [[sum(m[y][x] for m in maps) / len(maps) for x in range(cols)] for y in range(rows)]
    return lambda item, out_dir: {"depth": avg}
