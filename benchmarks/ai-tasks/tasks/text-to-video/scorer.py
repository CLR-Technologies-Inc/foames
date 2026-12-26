"""Rated primary (rubric_score, from blinded raters); automatic share of clips with visible
motion."""

import shutil

from foames_ai_tasks import genkit, media
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
    "rubric_score": {"higher_is_better": True, "description": "Mean rubric score (1-5) from at least two blinded raters."},
    "motion_present_rate": {"higher_is_better": True, "description": "Share of clips whose mean frame-to-frame change is at least 0.5 grey levels."},
}


def check(pred, item, ctx):
    pred = dict(pred)
    pred["_motion"] = genkit.motion(genkit.read_clip(ctx.resolve(pred["video"])))
    return pred


def item_stats(pred, item, ctx):
    return {"moving": 0.0 if pred is None else (1.0 if pred["_motion"] >= 0.5 else 0.0)}


def aggregate(stats, items, ctx):
    return {"motion_present_rate": mean([s["moving"] for s in stats])}


def oracle(item, out_dir, ctx):
    dest = out_dir / "video"
    shutil.copytree(ctx.media(item.reference["example_clip"]), dest, dirs_exist_ok=True)
    return {"video": str(dest)}


def examples(ctx):
    d = ctx.run_dir / "examples" / "text-to-video"
    frames = [media.Image.new(32, 32, 1, 40 * k) for k in range(4)]
    media.write_frames(d / "moving", frames, 2.0)
    media.write_frames(d / "still", [frames[0]] * 4, 2.0)
    media.write_frames(d / "short", frames[:2], 2.0)
    it = item("x1", {"prompt": "p"}, {"steps": ["stop the machine"]})
    return [
        example("frames change", "correct", [it], [{"video": "examples/text-to-video/moving"}], {"motion_present_rate": 1.0}),
        example("frames identical", "incorrect", [it], [{"video": "examples/text-to-video/still"}], {"motion_present_rate": 0.0}),
        example("two frames only", "malformed", [it], [{"video": "examples/text-to-video/short"}], {"motion_present_rate": 0.0}),
    ]
