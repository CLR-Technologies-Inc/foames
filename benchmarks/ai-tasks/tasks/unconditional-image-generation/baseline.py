"""Dev mean image: every sample is the pixel-wise mean of the dev reference patches."""

from foames_ai_tasks import media

NAME = "dev-mean-image"


def make(dev_items, ctx):
    imgs = [media.read_png(ctx.media(i.reference["image"])).gray() for i in dev_items]
    avg = bytearray(int(round(sum(c) / len(c))) for c in zip(*imgs))
    img = media.Image(32, 32, 1, avg)

    def predict(item, out_dir):
        media.write_png(out_dir / "sample.png", img)
        return {"image": str(out_dir / "sample.png")}

    return predict
