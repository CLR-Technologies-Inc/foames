"""Surface finish patches (brushed, bead-blasted, knurled, ground) as the reference set."""

from foames_ai_tasks import scenes
from foames_ai_tasks.synth import Rng


def generate(seed, ctx):
    rng = Rng(seed)
    rows = []
    for s, n in (("dev", 32), ("test", 48)):
        for k in range(1, n + 1):
            kind = scenes.FINISHES[(k - 1) % len(scenes.FINISHES)]
            iid = f"uig-{s}-{k:03d}"
            rows.append(
                {
                    "id": iid,
                    "split": s,
                    "group": f"sample-{s}-{k:03d}",
                    "input": {"sample_id": iid, "width": 32, "height": 32},
                    "reference": {"image": ctx.png(f"reference-images/{iid}.png", scenes.finish(rng, kind)), "finish": kind},
                }
            )
    return rows
