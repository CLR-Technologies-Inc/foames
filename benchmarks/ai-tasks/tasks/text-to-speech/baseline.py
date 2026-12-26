"""Silence: one second of silence for every sentence (the judge hears nothing)."""

from foames_ai_tasks import media

NAME = "silence"


def make(dev_items, ctx):
    def predict(item, out_dir):
        media.write_wav(out_dir / "speech.wav", [0.0] * 8000, 8000)
        return {"audio": str(out_dir / "speech.wav")}

    return predict
