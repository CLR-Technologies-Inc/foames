"""Brushed-metal surfaces with zero to three scratches, pits and stains, boxed. Split by lot."""

from foames_ai_tasks import draw, scenes
from foames_ai_tasks.synth import Rng, split_by_group


def generate(seed, ctx):
    rng = Rng(seed)
    lots = [f"LOT-{n:03d}" for n in range(1, 21)]
    split = split_by_group(lots, rng, test_fraction=0.6)
    rows = []
    for s, n in (("dev", 40), ("test", 60)):
        pool = [lot for lot in lots if split[lot] == s]
        for k in range(1, n + 1):
            img = scenes.surface(rng, 64, base=rng.randint(130, 175))
            truths = []
            for _ in range(rng.weighted([0, 1, 2, 3], [1, 4, 3, 2])):
                kind = rng.choice(scenes.DEFECT_KINDS)
                truths.append({"label": kind, "box": scenes.add_defect(img, rng, kind)})
            draw.add_noise(img, rng, 4)
            iid = f"od-{s}-{k:03d}"
            rows.append(
                {
                    "id": iid,
                    "split": s,
                    "group": rng.choice(pool),
                    "input": {"image": ctx.png(f"media/{iid}.png", img), "labels": list(scenes.DEFECT_KINDS)},
                    "reference": {"objects": truths},
                }
            )
    return rows
