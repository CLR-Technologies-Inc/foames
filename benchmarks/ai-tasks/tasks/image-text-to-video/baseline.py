"""Still clip: the input photo repeated for eight frames, whatever the instruction."""

from foames_ai_tasks import genkit

NAME = "still-clip"


def make(dev_items, ctx):
    def predict(item, out_dir):
        return {"video": genkit.still_clip_from(item.input["image"], out_dir)}

    return predict
