"""Drawn machine parts. Dev and test use different part types, so test types are unseen."""

import math

from foames_ai_tasks import draw, scenes
from foames_ai_tasks.media import Image
from foames_ai_tasks.synth import Rng

DEV_TYPES = sorted(scenes.PART_TYPES[:5])
TEST_TYPES = sorted(scenes.PART_TYPES[5:])
PART_COLORS = ["gray", "orange", "blue", "green", "yellow", "red"]


def generate(seed, ctx):
    rng = Rng(seed)
    rows = []
    for s, types, n in (("dev", DEV_TYPES, 40), ("test", TEST_TYPES, 60)):
        for k in range(1, n + 1):
            kind = types[(k - 1) % len(types)] if k <= len(types) else rng.choice(types)
            bg = tuple(rng.randint(40, 90) for _ in range(3))
            img = Image.new(48, 48, 3, bg)
            color = scenes.COLORS[rng.choice(PART_COLORS)]
            scenes.draw_part(img, kind, 24 + rng.uniform(-4, 4), 24 + rng.uniform(-4, 4), rng.uniform(11, 16), rng.uniform(0, math.pi), color, bg)
            draw.add_noise(img, rng, 6)
            iid = f"zic-{s}-{k:03d}"
            rows.append(
                {
                    "id": iid,
                    "split": s,
                    "group": kind,
                    "input": {"image": ctx.png(f"media/{iid}.png", img), "labels": list(types)},
                    "reference": kind,
                }
            )
    return rows
