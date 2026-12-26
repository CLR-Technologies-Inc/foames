"""Single beep: one 0.5 s, 880 Hz beep, whatever the brief."""

from foames_ai_tasks import genkit, media

NAME = "single-beep"


def make(dev_items, ctx):
    samples = genkit.tone(8000 // 2, 8000, 880.0)

    def predict(item, out_dir):
        media.write_wav(out_dir / "alert.wav", samples, 8000)
        return {"audio": str(out_dir / "alert.wav")}

    return predict
