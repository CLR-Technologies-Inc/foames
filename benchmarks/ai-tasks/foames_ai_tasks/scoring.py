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

"""Scoring a set of predictions: item statistics, aggregation, bootstrap intervals, failures.

A task's scorer.py provides

- ``METRICS``: ``{name: {"higher_is_better": bool, "description": str}}`` for every metric it
  reports;
- ``check(prediction, item, ctx)`` (optional): checks beyond the output schema, such as a file
  that must decode; raises ``Malformed``;
- ``item_stats(prediction_or_None, item, ctx) -> dict``: what the item contributes, with None
  for a failed or refused item, so failures are scored, never dropped;
- ``aggregate(stats, items, ctx) -> {metric: value}``: the metrics over a list of items;
- ``oracle(item, ctx) -> output``: a correct prediction built from the reference, used only by
  the mock adapter to check the scorer;
- ``examples(ctx)``: scorer test cases with known correct, incorrect and malformed predictions.

The 95% confidence interval of every metric is a percentile bootstrap over items: 1000 resamples
(or the scorer's ``BOOTSTRAP``) drawn with a fixed seed, so the same predictions always give the
same interval.
"""

from __future__ import annotations

import json
import math
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from foames_ai_tasks import metrics as M
from foames_ai_tasks import schema as jsonschema
from foames_ai_tasks.synth import Rng
from foames_ai_tasks.task import Item, Task

BOOTSTRAP = 1000


class Malformed(ValueError):
	"""A prediction that conforms to the schema but cannot be scored as it stands."""


@dataclass
class Ctx:
	task: Task
	root: Path  # dataset root
	run_dir: Path  # where prediction files live
	split: str = "test"
	dev_items: list[Item] = field(default_factory=list)
	cache: dict = field(default_factory=dict)
	judges: dict = field(default_factory=dict)  # item id -> {role: judge output}

	def resolve(self, path: str) -> Path:
		"""A path from a prediction: relative to the run folder, or absolute inside it."""
		p = Path(path)
		if not p.is_absolute():
			p = self.run_dir / p
		p = p.resolve()
		run = self.run_dir.resolve()
		if run not in p.parents and p != run:
			raise Malformed(f"output path {path!r} is outside the run folder")
		if not p.exists():
			raise Malformed(f"output file {path!r} does not exist")
		return p

	def media(self, rel: str) -> Path:
		"""A dataset media file."""
		return self.root / rel

	def out_dir(self, item_id: str, prefix: str = "outputs") -> Path:
		d = self.run_dir / prefix / _safe(item_id)
		d.mkdir(parents=True, exist_ok=True)
		return d

	def rel(self, path: Path) -> str:
		return Path(path).resolve().relative_to(self.run_dir.resolve()).as_posix()


def _safe(name: str) -> str:
	return "".join(c if c.isalnum() or c in "-_." else "_" for c in name)


def check_prediction(task: Task, output: Any, item: Item, ctx: Ctx) -> tuple[Any, str | None]:
	"""(prediction, None) when usable, else (None, reason)."""
	errors = jsonschema.validate(output, task.spec["output_schema"])
	if errors:
		return None, "; ".join(errors[:5])
	check = getattr(task.scorer, "check", None)
	if check is not None:
		try:
			checked = check(output, item, ctx)
		except Malformed as exc:
			return None, str(exc)
		except Exception as exc:  # a scorer must not crash on a bad prediction
			return None, f"{type(exc).__name__}: {exc}"
		if checked is not None:
			output = checked
	return output, None


def item_stats(task: Task, preds: list[Any], items: list[Item], ctx: Ctx) -> list[dict]:
	out = []
	for pred, item in zip(preds, items, strict=False):
		try:
			out.append(task.scorer.item_stats(pred, item, ctx))
		except Malformed:
			out.append(task.scorer.item_stats(None, item, ctx))
	return out


def _finite(v: Any) -> float | None:
	if v is None:
		return None
	try:
		v = float(v)
	except (TypeError, ValueError):
		return None
	return v if math.isfinite(v) else None


def bootstrap(
	task: Task, stats: list[dict], items: list[Item], ctx: Ctx, names: list[str], seed: int
) -> dict:
	"""95% percentile intervals for ``names``."""
	n = len(stats)
	reps = int(getattr(task.scorer, "BOOTSTRAP", BOOTSTRAP))
	if n < 2 or reps <= 0:
		return {name: None for name in names}
	rng = Rng(seed)
	draws: dict[str, list[float]] = {name: [] for name in names}
	for _ in range(reps):
		idx = [min(n - 1, int(rng.random() * n)) for _ in range(n)]
		try:
			values = task.scorer.aggregate([stats[i] for i in idx], [items[i] for i in idx], ctx)
		except (ValueError, ZeroDivisionError):
			continue
		for name in names:
			v = _finite(values.get(name))
			if v is not None:
				draws[name].append(v)
	out = {}
	for name in names:
		vals = sorted(draws[name])
		out[name] = [M.percentile(vals, 0.025), M.percentile(vals, 0.975)] if len(vals) >= 10 else None
	return out


def seed_for(task: Task, split: str) -> int:
	return zlib.crc32(f"{task.id}|{task.version}|{split}".encode()) & 0x7FFFFFFF


def score(
	task: Task,
	items: list[Item],
	outputs: list[Any],
	ctx: Ctx,
	ratings: dict | None = None,
	intervals: bool = True,
) -> dict:
	"""Score ``outputs`` (None for failed items) and return metrics, intervals and statuses."""
	stats = item_stats(task, outputs, items, ctx)
	values = task.scorer.aggregate(stats, items, ctx)
	names = [task.primary, *task.secondary]
	sources = {name: "automatic" for name in names}
	for name in getattr(task.scorer, "JUDGED_METRICS", ()):
		sources[name] = "model_judge"  # computed from a judge model's output, and labelled so
	if task.scoring == "rated":
		from foames_ai_tasks import ratings as R

		rated = R.primary_from_ratings(task, items, outputs, ratings)
		values[task.primary] = rated["value"]
		sources[task.primary] = rated["source"]
		for k, v in rated["extra"].items():
			values[k] = v
	missing = [n for n in names if n not in values]
	if missing:
		raise ValueError(f"{task.id}: aggregate() did not return {missing}")
	seed = seed_for(task, ctx.split)
	ci = (
		bootstrap(
			task, stats, items, ctx, [n for n in names if sources[n] in ("automatic", "model_judge")], seed
		)
		if intervals
		else {}
	)
	if task.scoring == "rated" and values.get(task.primary) is not None and intervals:
		from foames_ai_tasks import ratings as R

		ci[task.primary] = R.rating_interval(task, items, outputs, ratings, seed)
	result = {}
	for name in names:
		result[name] = {
			"value": _finite(values.get(name)),
			"ci95": ci.get(name),
			"higher_is_better": task.higher_is_better(name),
			"source": sources[name] if values.get(name) is not None else "not_measured",
		}
	extras = {k: v for k, v in values.items() if k not in names}
	return {"metrics": result, "extra": json.loads(json.dumps(extras, default=str))}
