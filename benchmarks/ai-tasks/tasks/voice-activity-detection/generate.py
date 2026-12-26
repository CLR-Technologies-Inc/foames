"""Five-second shop-floor recordings with zero to two spoken notes at random times."""

from foames_ai_tasks import audio as A
from foames_ai_tasks.synth import Rng

SECONDS = 5.0


def generate(seed, ctx):
    rng = Rng(seed)
    rows = []
    n = int(SECONDS * A.RATE)
    for s, count in (("dev", 24), ("test", 36)):
        for k in range(1, count + 1):
            speech = [0.0] * n
            segments = []
            cursor = rng.uniform(0.1, 1.0)
            for _ in range(rng.weighted([0, 1, 2], [1, 3, 3])):
                text, _ = A.operator_note(rng)
                words = text.split()
                said = ctx.speak(" ".join(words[: rng.randint(2, 4)]), A.RATE)
                start = int(cursor * A.RATE)
                if start + len(said) >= n:
                    break
                speech[start : start + len(said)] = said
                segments.append([round(start / A.RATE, 3), round((start + len(said)) / A.RATE, 3)])
                cursor = (start + len(said)) / A.RATE + rng.uniform(0.3, 1.2)
            noise = A.shop_noise(rng, n)
            if segments:
                mixed = A.mix_at_snr(speech, noise, rng.uniform(0, 15))
            else:
                mixed = A.clip([0.5 * v for v in noise])
            iid = f"vad-{s}-{k:03d}"
            rows.append(
                {
                    "id": iid,
                    "split": s,
                    "group": f"recording-{s}-{k:03d}",
                    "input": {"audio": ctx.wav(f"media/{iid}.wav", mixed, A.RATE), "duration_s": SECONDS},
                    "reference": {"segments": segments},
                }
            )
    return rows
