# Copyright 2026 CLR Technologies Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0

"""Symmetric Chamfer distance in mm; F-score at 2 mm as the secondary metric."""

import shutil

from foames_ai_tasks import media
from foames_ai_tasks import metrics as M
from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"chamfer_mm": {
		"higher_is_better": False,
		"description": "Mean nearest-point distance prediction->reference plus reference->prediction, mm (each part capped at 50).",
	},
	"f_score_2mm": {
		"higher_is_better": True,
		"description": "Harmonic mean of the shares of predicted and reference points within 2 mm of the other set.",
	},
}
ORACLE = {"max": 0.0}
CAP = 50.0
SAMPLES = 1500  # both clouds are thinned to at most this many points, the same way


def _thin(pts):
	if len(pts) <= SAMPLES:
		return pts
	step = len(pts) / SAMPLES
	return [pts[int(i * step)] for i in range(SAMPLES)]


def compare(pred_pts, ref_pts):
	a, b = _thin(pred_pts), _thin(ref_pts)
	da, db = M.nearest_distances(a, b), M.nearest_distances(b, a)
	chamfer = min(CAP, mean(da) + mean(db))
	p = mean([1.0 if d <= 2 else 0.0 for d in da])
	r = mean([1.0 if d <= 2 else 0.0 for d in db])
	return {"chamfer": chamfer, "f": 2 * p * r / (p + r) if p + r else 0.0}


def check(pred, item, ctx):
	path = ctx.resolve(pred["model"])
	if path.suffix.lower() not in (".obj", ".xyz"):
		raise Malformed("the model must be an .obj or .xyz file")
	try:
		pts = media.read_points(path, max_points=20000)
	except media.MediaError as exc:
		raise Malformed(f"unreadable model: {exc}") from None
	pred = dict(pred)
	pred["_cmp"] = compare(pts, media.read_points(ctx.media(item.reference["points"]), max_points=20000))
	return pred


def item_stats(pred, item, ctx):
	return {"chamfer": CAP, "f": 0.0} if pred is None else pred["_cmp"]


def aggregate(stats, items, ctx):
	return {"chamfer_mm": mean([s["chamfer"] for s in stats]), "f_score_2mm": mean([s["f"] for s in stats])}


def oracle(item, out_dir, ctx):
	dest = out_dir / "model.xyz"
	shutil.copyfile(ctx.media(item.reference["points"]), dest)
	return {"model": str(dest)}


def examples(ctx):
	d = ctx.run_dir / "examples" / "image-to-3d"
	ref = [(float(x), float(y), 0.0) for x in range(0, 10, 2) for y in range(0, 10, 2)]
	media.write_points(d / "ref.xyz", ref)
	media.write_points(d / "up3.xyz", [(x, y, 3.0) for x, y, _ in ref])  # every point 3 mm off
	(d / "bad.xyz").write_text("1 2\n")
	it = item("x1", {"top": "t.png", "front": "f.png", "side": "s.png"}, {"points": str(d / "ref.xyz")})
	return [
		example(
			"exact points",
			"correct",
			[it],
			[{"model": "examples/image-to-3d/ref.xyz"}],
			{"chamfer_mm": 0.0, "f_score_2mm": 1.0},
		),
		example(
			"shifted 3 mm",
			"incorrect",
			[it],
			[{"model": "examples/image-to-3d/up3.xyz"}],
			{"chamfer_mm": 6.0, "f_score_2mm": 0.0},
		),
		example(
			"two coordinates per line",
			"malformed",
			[it],
			[{"model": "examples/image-to-3d/bad.xyz"}],
			{"chamfer_mm": CAP, "f_score_2mm": 0.0},
		),
	]
