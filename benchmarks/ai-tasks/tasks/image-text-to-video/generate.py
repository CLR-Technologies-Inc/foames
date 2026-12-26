"""Photos of a circuit board with one empty footprint, an instruction to fit a named
component, and a reference clip of the component sliding in from the board edge."""

from foames_ai_tasks import scenes
from foames_ai_tasks.synth import Rng

FRAMES = 8
EDGES = {"left": (-16, None), "right": (66, None), "top": (None, -14), "bottom": (None, 66)}


def frames_for(board_seed, present, target, edge):
    slots = {}
    still = scenes.assembly(Rng(board_seed), present, slots=slots)
    tx, ty = slots[target]
    sx, sy = EDGES[edge]
    sx = tx if sx is None else sx
    sy = ty if sy is None else sy
    frames = []
    for f in range(FRAMES):
        img = scenes.assembly(Rng(board_seed), present)
        t = min(1.0, f / (FRAMES - 2))  # arrives on the second-last frame and stays
        scenes.draw_component(img, target, round(sx + (tx - sx) * t), round(sy + (ty - sy) * t))
        frames.append(img)
    return still, frames, (tx, ty)


def generate(seed, ctx):
    rng = Rng(seed)
    combos = rng.shuffle([(c, e) for c in scenes.COMPONENTS for e in sorted(EDGES)])  # 20 combinations
    rows = []
    for s, picks in (("dev", combos[:6]), ("test", combos[6:])):
        for k, (target, edge) in enumerate(picks, start=1):
            others = [c for c in scenes.COMPONENTS if c != target]
            present = {c for c in others if rng.random() < 0.75}
            board_seed = rng.randint(1, 10**9)
            still, frames, (tx, ty) = frames_for(board_seed, present, target, edge)
            iid = f"it2v-{s}-{k:03d}"
            empty = sorted(set(scenes.COMPONENTS) - present - {target})
            instruction = f"Show the {target} being brought in from the {edge} edge of the board and seated on its empty footprint."
            rows.append(
                {
                    "id": iid,
                    "split": s,
                    "group": f"board-{s}-{k:03d}",
                    "input": {"image": ctx.png(f"inputs/{iid}.png", still), "instruction": instruction},
                    "reference": {
                        "target": target,
                        "edge": edge,
                        "slot_box": [tx - 1, ty - 1, 16, 14],
                        "other_empty": empty,
                        "example_clip": ctx.frames(f"reference-clips/{iid}", frames, 4.0),
                    },
                }
            )
    return rows
