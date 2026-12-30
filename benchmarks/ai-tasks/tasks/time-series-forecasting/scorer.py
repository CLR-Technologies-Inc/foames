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

"""MASE with weekly seasonality (m = 7), averaged over series and origins; MAE as secondary."""

from foames_ai_tasks import metrics as M
from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"mase": {
		"higher_is_better": False,
		"description": "Forecast MAE over the in-sample MAE of the 7-day seasonal naive forecast, averaged over items.",
	},
	"mae": {
		"higher_is_better": False,
		"description": "Mean absolute error in units per day, averaged over items.",
	},
}
ORACLE = {"max": 0.0}
SEASON = 7


def check(pred, item, ctx):
	if len(pred["forecast"]) != item.input["horizon"]:
		raise Malformed(f"forecast has {len(pred['forecast'])} values, horizon is {item.input['horizon']}")
	return pred


def item_stats(pred, item, ctx):
	actual = item.reference["actual"]
	# A failed item is scored as a forecast of zero units: no forecast, nothing planned.
	forecast = [0.0] * len(actual) if pred is None else pred["forecast"]
	return {
		"mase": M.mase(forecast, actual, item.input["history"], SEASON),
		"mae": M.mae(forecast, actual),
	}


def aggregate(stats, items, ctx):
	return {"mase": mean([s["mase"] for s in stats]), "mae": mean([s["mae"] for s in stats])}


def oracle(item, out_dir, ctx):
	return {"forecast": list(item.reference["actual"])}


def examples(ctx):
	history = [10, 10, 10, 10, 10, 10, 10, 12, 12, 12, 12, 12, 12, 12]  # seasonal naive in-sample MAE = 2
	it = item(
		"x1", {"series_id": "s", "history": history, "horizon": 2, "frequency": "daily"}, {"actual": [13, 15]}
	)
	return [
		example("perfect", "correct", [it], [{"forecast": [13, 15]}], {"mase": 0.0, "mae": 0.0}),
		# Errors 1 and 3: MAE 2, MASE 2 / 2 = 1.
		example("seasonal naive", "incorrect", [it], [{"forecast": [12, 12]}], {"mase": 1.0, "mae": 2.0}),
		# A wrong-length forecast is rejected; the item is scored as zeros: MAE 14, MASE 7.
		example("wrong length", "malformed", [it], [{"forecast": [13]}], {"mase": 7.0, "mae": 14.0}),
	]
