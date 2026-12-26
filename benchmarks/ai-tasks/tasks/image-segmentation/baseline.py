"""All background: an empty mask (no defect pixels) of the photo's size."""

from foames_ai_tasks import media
from foames_ai_tasks.taskkit import write_mask

NAME = "all-background"


def make(dev_items, ctx):
    def predict(item, out_dir):
        img = media.read_png(item.input["image"])
        return {"mask": write_mask(out_dir / "mask.png", [0] * (img.width * img.height), img.width, img.height)}

    return predict
