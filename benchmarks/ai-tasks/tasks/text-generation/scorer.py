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

"""Rated primary (rubric_score, from blinded raters); automatic open-issue coverage and
unsupported-claim count."""

from foames_ai_tasks import shiftlog as L
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"rubric_score": {
		"higher_is_better": True,
		"description": "Mean rubric score (1-5) from at least two blinded raters.",
	},
	"open_issue_coverage": {
		"higher_is_better": True,
		"description": "Share of open issues whose id the handover names.",
	},
	"unsupported_claims": {
		"higher_is_better": False,
		"description": "Numbers and machine ids per handover that the records do not support.",
	},
}


def allowed(item):
	inp, ref = item.input, item.reference
	nums = set()
	for p in inp["production"]:
		nums |= {float(p["good"]), float(p["scrap"])}
	nums |= {
		float(sum(p["good"] for p in inp["production"])),
		float(sum(p["scrap"] for p in inp["production"])),
	}
	for e in inp["downtime"]:
		h, m = e["start"].split(":")
		nums |= {float(e["minutes"]), float(h), float(m)}
	for i in inp["open_issues"]:
		nums |= {float(n) for n in L.numbers_in(i["id"] + " " + i["detail"])}
		nums.add(float(i["id"].split("-")[1]))
	nums |= {float(v) for v in ref["facts"].values() if isinstance(v, (int, float))}
	nums |= {float(v) for v in ref["by_machine"].values()} | {float(v) for v in ref["by_reason"].values()}
	machines = {p["machine"] for p in inp["production"]}
	return nums, machines


def item_stats(pred, item, ctx):
	issues = item.input["open_issues"]
	if pred is None:
		return {"coverage": 0.0, "unsupported": 0}
	text = pred["handover"]
	hit = sum(1 for i in issues if i["id"].lower() in text.lower())
	# Issue ids such as QH-131 are read as machine-like tokens; allow them.
	nums, machines = allowed(item)
	machines |= {i["id"] for i in issues}
	return {"coverage": hit / len(issues), "unsupported": L.unsupported_claims(text, nums, machines)}


def aggregate(stats, items, ctx):
	return {
		"open_issue_coverage": mean([s["coverage"] for s in stats]),
		"unsupported_claims": mean([s["unsupported"] for s in stats]),
	}


def oracle(item, out_dir, ctx):
	return {"handover": item.reference["handover"]}


def examples(ctx):
	inp = {
		"shift": "LINE-A day shift",
		"production": [{"machine": "CNC-01", "good": 500, "scrap": 4}],
		"downtime": [{"start": "07:00", "machine": "CNC-01", "reason": "jam", "minutes": 12}],
		"open_issues": [
			{"kind": "quality hold", "id": "QH-131", "machine": "CNC-01", "detail": "lot held for burrs"},
			{"kind": "andon call", "id": "AC-140", "machine": "CNC-01", "detail": "material call"},
		],
	}
	ref = {
		"handover": "",
		"facts": {"total_minutes": 12, "stops": 1},
		"by_machine": {"CNC-01": 12},
		"by_reason": {"jam": 12},
	}
	it = item("x1", inp, ref)
	return [
		example(
			"both issues, supported",
			"correct",
			[it],
			[{"handover": "QH-131 and AC-140 open on CNC-01. One 12 minute jam."}],
			{"open_issue_coverage": 1.0, "unsupported_claims": 0.0},
		),
		# Names one of two issues and invents CNC-09 and 90 minutes.
		example(
			"one issue, two inventions",
			"incorrect",
			[it],
			[{"handover": "QH-131 open. CNC-09 down for 90 minutes."}],
			{"open_issue_coverage": 0.5, "unsupported_claims": 2.0},
		),
		example("no handover field", "malformed", [it], [{"text": "x"}], {"open_issue_coverage": 0.0}),
	]
