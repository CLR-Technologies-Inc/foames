"""Dev mean box: a box with the mean dev bounding box, centred and standing on z = 0."""

from foames_ai_tasks import media, solids

NAME = "dev-mean-box"


def make(dev_items, ctx):
    ext = [0.0, 0.0, 0.0]
    for it in dev_items:
        lo, hi = solids.bbox(media.read_points(ctx.media(it.reference["points"]), max_points=20000))
        for i in range(3):
            ext[i] += (hi[i] - lo[i]) / len(dev_items)
    pts = solids.box_with_bore(*ext, step=2.5)

    def predict(item, out_dir):
        media.write_points(out_dir / "model.xyz", pts)
        return {"model": str(out_dir / "model.xyz")}

    return predict
