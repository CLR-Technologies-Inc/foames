"""Dev mean positions: each keypoint is placed at its mean position over the dev photos."""

NAME = "dev-mean-positions"


def make(dev_items, ctx):
    sums = {}
    for it in dev_items:
        for k in it.reference["keypoints"]:
            s = sums.setdefault(k["name"], [0.0, 0.0, 0])
            s[0] += k["x"]
            s[1] += k["y"]
            s[2] += 1
    means = {n: (x / c, y / c) for n, (x, y, c) in sums.items()}
    return lambda item, out_dir: {"keypoints": [{"name": n, "x": means[n][0], "y": means[n][1]} for n in item.input["names"] if n in means]}
