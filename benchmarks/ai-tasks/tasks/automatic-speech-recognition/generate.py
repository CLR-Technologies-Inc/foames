"""Spoken operator notes over shop-floor noise. Machines are split by group."""

from foames_ai_tasks import audio as A
from foames_ai_tasks.synth import Rng, split_by_group


def generate(seed, ctx):
    rng = Rng(seed)
    split = split_by_group(list(A.MACHINES), rng, test_fraction=0.5)
    rows = []
    counts = {"dev": 0, "test": 0}
    want = {"dev": 24, "test": 36}
    while counts["dev"] < want["dev"] or counts["test"] < want["test"]:
        text, facts = A.operator_note(rng)
        s = split[facts["machine"]]
        if counts[s] >= want[s]:
            continue
        counts[s] += 1
        speech = [0.0] * int(0.3 * A.RATE) + ctx.speak(text, A.RATE) + [0.0] * int(0.3 * A.RATE)
        snr = rng.uniform(5, 20)
        mixed = A.mix_at_snr(speech, A.shop_noise(rng, len(speech)), snr)
        iid = f"asr-{s}-{counts[s]:03d}"
        rows.append(
            {
                "id": iid,
                "split": s,
                "group": facts["machine"],
                "input": {"audio": ctx.wav(f"media/{iid}.wav", mixed, A.RATE)},
                "reference": {"text": text},
                "meta": {"snr_db": round(snr, 1)},
            }
        )
    return rows
