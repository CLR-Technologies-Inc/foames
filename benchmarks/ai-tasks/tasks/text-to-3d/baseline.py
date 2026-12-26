"""Dev mean box: a solid box with the mean dev X, Y and Z extents and no bore."""

from foames_ai_tasks import media, solids

NAME = "dev-mean-box"


def make(dev_items, ctx):
    dims = [sum(i.reference["dims"][k] for i in dev_items) / len(dev_items) for k in "xyz"]
    pts = solids.box_with_bore(*dims)

    def predict(item, out_dir):
        media.write_points(out_dir / "model.xyz", pts)
        return {"model": str(out_dir / "model.xyz")}

    return predict
