"""Parts laid out on a bench. Test part types never appear in dev, so test classes are unseen."""

from foames_ai_tasks import draw, scenes
from foames_ai_tasks.media import Image
from foames_ai_tasks.synth import Rng

DEV_TYPES = sorted(scenes.PART_TYPES[:5])
TEST_TYPES = sorted(scenes.PART_TYPES[5:])
PART_COLORS = ["gray", "orange", "blue", "green", "yellow", "red"]


def generate(seed, ctx):
    rng = Rng(seed)
    rows = []
    for s, types, n in (("dev", DEV_TYPES, 30), ("test", TEST_TYPES, 45)):
        for k in range(1, n + 1):
            bg = tuple(rng.randint(40, 90) for _ in range(3))
            img = Image.new(64, 64, 3, bg)
            kinds = [rng.choice(types) for _ in range(rng.randint(1, 3))]
            objects = scenes.place_parts(rng, img, kinds, bg, PART_COLORS)
            draw.add_noise(img, rng, 5)
            queries = sorted({o["label"] for o in objects} | set(rng.sample(types, 2)))
            iid = f"zod-{s}-{k:03d}"
            rows.append(
                {
                    "id": iid,
                    "split": s,
                    "group": "dev types" if s == "dev" else "test types",
                    "input": {"image": ctx.png(f"media/{iid}.png", img), "labels": queries},
                    "reference": {"objects": objects},
                }
            )
    return rows
