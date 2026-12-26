"""Brushed-metal surface patches, good or with a scratch, pit or stain. Split by coil lot."""

from foames_ai_tasks import draw, scenes
from foames_ai_tasks.synth import Rng, split_by_group


def generate(seed, ctx):
    rng = Rng(seed)
    lots = [f"LOT-{n:03d}" for n in range(1, 21)]
    split = split_by_group(lots, rng, test_fraction=0.6)
    want = {"dev": 40, "test": 60}
    made = {"dev": 0, "test": 0}
    rows = []
    for s in ("dev", "test"):
        pool = [lot for lot in lots if split[lot] == s]
        while made[s] < want[s]:
            made[s] += 1
            lot = rng.choice(pool)
            img = scenes.surface(rng, 48, base=rng.randint(130, 175))
            label = "defective" if rng.random() < 0.35 else "good"
            if label == "defective":
                for _ in range(rng.randint(1, 2)):
                    scenes.add_defect(img, rng, rng.choice(scenes.DEFECT_KINDS))
            draw.add_noise(img, rng, 4)
            iid = f"ic-{s}-{made[s]:03d}"
            rows.append(
                {
                    "id": iid,
                    "split": s,
                    "group": lot,
                    "input": {"image": ctx.png(f"media/{iid}.png", img), "labels": ["good", "defective"]},
                    "reference": label,
                }
            )
    return rows
