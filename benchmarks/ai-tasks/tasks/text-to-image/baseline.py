"""Blank plate: the fixture plate on a light background, with no part and no arrow."""

from foames_ai_tasks import draw, media

NAME = "blank-plate"


def make(dev_items, ctx):
    img = media.Image.new(64, 64, 3, (235, 235, 235))
    draw.fill_rect(img, 6, 6, 52, 52, (170, 170, 175))

    def predict(item, out_dir):
        media.write_png(out_dir / "image.png", img)
        return {"image": str(out_dir / "image.png")}

    return predict
