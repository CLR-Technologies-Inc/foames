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

"""Dimensional rubric, checked automatically: X, Y and Z extents and the bore diameter."""

import shutil

from foames_ai_tasks import media, solids
from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"dimensional_score": {
		"higher_is_better": True,
		"description": "Share of the four dimension checks passed, averaged over parts.",
	},
	"all_checks_rate": {"higher_is_better": True, "description": "Share of parts that pass all four checks."},
}


def tolerance(nominal):
	return max(1.0, 0.03 * nominal)


def checks(points, dims):
	lo, hi = solids.bbox(points)
	ext = [hi[i] - lo[i] for i in range(3)]
	bore = solids.bore_diameter(points)
	out = [abs(ext[i] - dims[k]) <= tolerance(dims[k]) for i, k in enumerate("xyz")]
	out.append(bore is not None and abs(bore - dims["bore"]) <= tolerance(dims["bore"]))
	return out


def check(pred, item, ctx):
	path = ctx.resolve(pred["model"])
	if path.suffix.lower() not in (".obj", ".xyz"):
		raise Malformed("the model must be an .obj or .xyz file")
	try:
		pts = media.read_points(path, max_points=20000)
	except media.MediaError as exc:
		raise Malformed(f"unreadable model: {exc}") from None
	pred = dict(pred)
	pred["_checks"] = checks(pts, item.reference["dims"])
	return pred


def item_stats(pred, item, ctx):
	c = [False] * 4 if pred is None else pred["_checks"]
	return {"score": sum(c) / 4, "all": 1.0 if all(c) else 0.0}


def aggregate(stats, items, ctx):
	return {
		"dimensional_score": mean([s["score"] for s in stats]),
		"all_checks_rate": mean([s["all"] for s in stats]),
	}


def oracle(item, out_dir, ctx):
	dest = out_dir / "model.xyz"
	shutil.copyfile(ctx.media(item.reference["example_model"]), dest)
	return {"model": str(dest)}


def examples(ctx):
	d = ctx.run_dir / "examples" / "text-to-3d"
	dims = {"x": 40, "y": 30, "z": 20, "bore": 10}
	media.write_points(d / "good.xyz", solids.box_with_bore(40, 30, 20, 10))
	media.write_points(d / "solid.xyz", solids.box_with_bore(40, 30, 25))  # no bore, 5 mm too tall
	(d / "bad.obj").write_text("v 0 0 0\nv 1 0 0\nf 1 2 9\n")
	it = item("x1", {"prompt": "block", "units": "mm"}, {"shape": "block", "dims": dims})
	return [
		example(
			"right block",
			"correct",
			[it],
			[{"model": "examples/text-to-3d/good.xyz"}],
			{"dimensional_score": 1.0, "all_checks_rate": 1.0},
		),
		example(
			"no bore, too tall",
			"incorrect",
			[it],
			[{"model": "examples/text-to-3d/solid.xyz"}],
			{"dimensional_score": 0.5, "all_checks_rate": 0.0},
		),
		example(
			"face refers to a missing vertex",
			"malformed",
			[it],
			[{"model": "examples/text-to-3d/bad.obj"}],
			{"dimensional_score": 0.0},
		),
	]
