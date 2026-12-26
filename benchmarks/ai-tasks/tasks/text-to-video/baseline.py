"""Static clip: eight identical frames of the running machine, whatever the prompt."""

from foames_ai_tasks import media, scenes

NAME = "static-clip"


def make(dev_items, ctx):
    frame = scenes.panel({"running": True, "isolator_on": True})

    def predict(item, out_dir):
        media.write_frames(out_dir / "video", [frame] * 8, 2.0)
        return {"video": str(out_dir / "video")}

    return predict
