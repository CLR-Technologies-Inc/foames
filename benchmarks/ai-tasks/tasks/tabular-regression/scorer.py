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

"""MAE in seconds; RMSE as secondary."""

import math

from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item

METRICS = {
	"mae": {"higher_is_better": False, "description": "Mean absolute error of the cycle time, seconds."},
	"rmse": {"higher_is_better": False, "description": "Root mean squared error, seconds."},
}


def check(pred, item, ctx):
	if not math.isfinite(pred["cycle_time_s"]):
		raise Malformed("cycle time is not finite")
	return pred


def item_stats(pred, item, ctx):
	# A failed item is scored as a prediction of 0 s.
	p = 0.0 if pred is None else float(pred["cycle_time_s"])
	e = p - item.reference["cycle_time_s"]
	return {"ae": abs(e), "se": e * e}


def aggregate(stats, items, ctx):
	n = len(stats)
	return {"mae": sum(s["ae"] for s in stats) / n, "rmse": math.sqrt(sum(s["se"] for s in stats) / n)}


def oracle(item, out_dir, ctx):
	return {"cycle_time_s": item.reference["cycle_time_s"]}


ORACLE = {"max": 0.0}


def examples(ctx):
	f = {
		"material": "aluminum",
		"features_count": 5,
		"tolerance_mm": 0.05,
		"stock_volume_cm3": 100,
		"tool_changes": 2,
		"machine_class": "3-axis",
		"batch_size": 10,
	}
	items = [
		item("x1", {"features": f}, {"cycle_time_s": 300.0}),
		item("x2", {"features": f}, {"cycle_time_s": 500.0}),
	]
	return [
		example(
			"exact",
			"correct",
			items,
			[{"cycle_time_s": 300.0}, {"cycle_time_s": 500.0}],
			{"mae": 0.0, "rmse": 0.0},
		),
		example(
			"off by 30 and 40",
			"incorrect",
			items,
			[{"cycle_time_s": 330.0}, {"cycle_time_s": 460.0}],
			{"mae": 35.0, "rmse": math.sqrt((900 + 1600) / 2)},
		),
		example("negative time", "malformed", items[:1], [{"cycle_time_s": -5}], {"mae": 300.0}),
	]
