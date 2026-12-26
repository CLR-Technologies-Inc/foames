"""Circuit assemblies with some components left off, and questions about what is fitted."""

from foames_ai_tasks import draw, scenes
from foames_ai_tasks.synth import Rng


def generate(seed, ctx):
    rng = Rng(seed)
    rows = []
    for s, n in (("dev", 40), ("test", 60)):
        for k in range(1, n + 1):
            missing = set(rng.sample(scenes.COMPONENTS, rng.weighted([0, 1, 2], [3, 4, 2])))
            present = set(scenes.COMPONENTS) - missing
            img = scenes.assembly(rng, present)
            draw.add_noise(img, rng, 6)
            if rng.random() < 0.7:
                comp = rng.choice(sorted(missing)) if missing and rng.random() < 0.5 else rng.choice(scenes.COMPONENTS)
                q, a, kind = f"Is the {comp} fitted?", "yes" if comp in present else "no", "yes-no"
            else:
                q, a, kind = "How many components are missing?", str(len(missing)), "count"
            iid = f"vqa-{s}-{k:03d}"
            rows.append(
                {
                    "id": iid,
                    "split": s,
                    "group": f"board-{s}-{k:03d}",
                    "input": {"image": ctx.png(f"media/{iid}.png", img), "question": q, "components": list(scenes.COMPONENTS)},
                    "reference": {"answer": a, "kind": kind},
                }
            )
    return rows
