"""Clips of a board being assembled step by step; in most clips one step is skipped."""

from foames_ai_tasks import draw, scenes
from foames_ai_tasks.synth import Rng


def generate(seed, ctx):
    rng = Rng(seed)
    rows = []
    for s, n in (("dev", 30), ("test", 45)):
        for k in range(1, n + 1):
            order = rng.shuffle(list(scenes.COMPONENTS))
            steps = [f"fit {c}" for c in order]
            skipped = rng.choice(order) if rng.random() < 0.75 else None
            layout_seed = rng.randint(1, 10**6)
            frames, present = [], set()
            noise_rng = Rng(layout_seed + 1)
            for c in [None] + order:
                if c is not None and c != skipped:
                    present.add(c)
                elif c is not None:
                    continue  # the skipped step leaves no frame
                img = scenes.assembly(Rng(layout_seed), set(present))
                draw.add_noise(img, noise_rng, 5)
                frames.append(img)
            iid = f"vtt-{s}-{k:03d}"
            rows.append(
                {
                    "id": iid,
                    "split": s,
                    "group": f"board-{s}-{k:03d}",
                    "input": {
                        "video": ctx.frames(f"media/{iid}", frames, 1.0),
                        "steps": steps,
                        "question": "Which step of the work instruction was skipped? Answer with the step as written, or none.",
                    },
                    "reference": {"answer": "none" if skipped is None else f"fit {skipped}"},
                }
            )
    return rows
