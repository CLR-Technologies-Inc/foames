"""Spoken notes mixed with machine noise (input) and the clean speech (target)."""

from foames_ai_tasks import audio as A
from foames_ai_tasks.synth import Rng


def generate(seed, ctx):
    rng = Rng(seed)
    rows = []
    for s, count in (("dev", 24), ("test", 36)):
        for k in range(1, count + 1):
            text, _ = A.operator_note(rng)
            clean = [0.0] * int(0.2 * A.RATE) + ctx.speak(text, A.RATE) + [0.0] * int(0.2 * A.RATE)
            snr = rng.uniform(0, 10)
            noisy = A.mix_at_snr(clean, A.shop_noise(rng, len(clean)), snr)
            iid = f"a2a-{s}-{k:03d}"
            rows.append(
                {
                    "id": iid,
                    "split": s,
                    "group": f"recording-{s}-{k:03d}",
                    "input": {"audio": ctx.wav(f"media/{iid}.wav", noisy, A.RATE)},
                    "reference": {"audio": ctx.wav(f"reference-audio/{iid}.wav", clean, A.RATE)},
                    "meta": {"snr_db": round(snr, 1)},
                }
            )
    return rows
