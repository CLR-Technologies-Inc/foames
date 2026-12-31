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

"""Blinded rating of generated content, and scores from those ratings.

Tasks whose primary metric is a rubric (``scoring: rated``) are scored by raters, not code:

1. ``foames-ai-tasks blind RUN_DIR --out PACKET`` copies each item's input and output into
   ``PACKET/items/<blind id>/`` under random ids, with no model name, file name or order that
   could identify the system, writes ``rubric.md`` from the task's rubric.yaml and a ratings
   template, and keeps the key (blind id to item id) in ``RUN_DIR/blind-key.json``. A packet
   may mix several runs, so raters cannot tell systems apart.
2. At least two raters fill in a CSV each: ``blind_id, rater_id, rater_type, <criterion>...``.
   ``rater_type`` is ``human`` or ``model``.
3. ``foames-ai-tasks score RUN_DIR --ratings a.csv b.csv`` maps the ratings back and computes
   the primary score of the model and of the trivial baseline, whose outputs are in the same
   packet under the same kind of blind id: per item, the mean over raters of the mean over criteria; over the split,
   the mean over items, with a failed or refused item at the bottom of the scale.

The score's ``source`` is ``human`` when at least two human raters rated every scored item,
``model_judge`` when the ratings come from models (reported under that label, never as a human
score), ``automatic`` when every item failed (each then scores the scale minimum and nobody
rated anything), and ``not_measured`` otherwise. Each rater gives one row per item. Rater agreement is Krippendorff's alpha (interval) on
the per-rater item means, and is reported with every rated score.
"""

from __future__ import annotations

import csv
import json
import math
import shutil
from pathlib import Path

from foames_ai_tasks import dataset as D
from foames_ai_tasks import metrics as M
from foames_ai_tasks import yamlsub
from foames_ai_tasks.synth import Rng
from foames_ai_tasks.task import Item, Task

BASELINE_PREFIX = "baseline::"


class RatingError(ValueError):
	pass


def load_rubric(task: Task) -> dict:
	rubric = yamlsub.load(task.folder / "rubric.yaml")
	for key in ("id", "version", "scale", "criteria"):
		if key not in rubric:
			raise RatingError(f"{task.id}: rubric.yaml lacks {key!r}")
	return rubric


def rubric_markdown(task: Task) -> str:
	rubric = load_rubric(task)
	lo, hi = rubric["scale"]["min"], rubric["scale"]["max"]
	lines = [
		f"# Rating rubric: {task.id} ({rubric['id']} {rubric['version']})",
		"",
		rubric.get("instructions", "").strip(),
		"",
		f"Score every criterion from {lo} (worst) to {hi} (best). Rate each item on its own; the",
		"items come from several systems in random order, and nothing in a packet says which.",
		"",
	]
	for c in rubric["criteria"]:
		lines.append(f"## {c['id']}")
		lines.append("")
		lines.append(c["description"].strip())
		lines.append("")
		for level, text in sorted((c.get("anchors") or {}).items(), key=lambda kv: int(kv[0])):
			lines.append(f"- **{level}**: {text}")
		lines.append("")
	return "\n".join(lines).rstrip() + "\n"


def make_packet(task: Task, runs: list[Path], out: Path, seed: int = 0) -> dict:
	"""Write a blinded packet for one or more runs of the same task."""
	rubric = load_rubric(task)
	out.mkdir(parents=True, exist_ok=True)
	(out / "items").mkdir(exist_ok=True)
	entries = []
	for run in runs:
		for name, prefix in (("predictions.jsonl", ""), ("baseline-predictions.jsonl", BASELINE_PREFIX)):
			path = run / name
			if not path.is_file():
				continue
			for line in path.read_text(encoding="utf-8").splitlines():
				if line.strip():
					rec = json.loads(line)
					entries.append((run, {**rec, "key": prefix + rec["id"]}))
	rng = Rng(seed or 1)
	order = rng.shuffle(list(range(len(entries))))
	keys: dict[Path, dict] = {run: {} for run in runs}
	for n, idx in enumerate(order):
		run, rec = entries[idx]
		blind = f"B{n + 1:04d}{int(rng.random() * 65535):04X}"
		folder = out / "items" / blind
		folder.mkdir(parents=True, exist_ok=True)
		root = D.root_for_run(task, json.loads((run / "run.json").read_text()))
		payload = {
			"input": _copy_files(rec.get("input"), root, folder, "input", task.spec["input_schema"]),
			"output": None,
			"status": rec["status"],
		}
		if rec["status"] == "ok":
			payload["output"] = _copy_files(rec["output"], run, folder, "output", task.spec["output_schema"])
		(folder / "item.json").write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n")
		keys[run][blind] = rec["key"]
	for run, key in keys.items():
		(run / "blind-key.json").write_text(
			json.dumps({"task": task.id, "packet": str(out), "key": key}, indent=1) + "\n"
		)
	(out / "rubric.md").write_text(rubric_markdown(task))
	with (out / "ratings-template.csv").open("w", newline="") as fh:
		writer = csv.writer(fh)
		writer.writerow(
			["blind_id", "rater_id", "rater_type", *[c["id"] for c in rubric["criteria"]], "comment"]
		)
		for blind in sorted(b for key in keys.values() for b in key):
			writer.writerow([blind, "", "human", *[""] * len(rubric["criteria"]), ""])
	return {"items": len(entries), "packet": str(out)}


def _copy_files(value, base: Path, folder: Path, label: str, schema: dict):
	"""Copy the files a value names at its ``format: path`` locations into the packet under
	neutral names, and return the value with those names."""
	from foames_ai_tasks.schema import map_paths, path_fields

	counter = [0]

	def copy(v: str) -> str:
		p = (base / v) if not Path(v).is_absolute() else Path(v)
		try:
			if not p.exists() or base.resolve() not in p.resolve().parents:
				return v
		except OSError:
			return v
		counter[0] += 1
		name = f"{label}-{counter[0]}{p.suffix}"
		if p.is_dir():
			shutil.copytree(p, folder / name, dirs_exist_ok=True)
		else:
			shutil.copy2(p, folder / name)
		return name

	if value is None:
		return None
	return map_paths(value, path_fields(schema), copy)


def load_ratings(task: Task, run: Path, files: list[Path]) -> dict:
	"""``{item_id: [{"rater", "type", "scores": {criterion: value}}]}`` for one run."""
	rubric = load_rubric(task)
	key_path = run / "blind-key.json"
	if not key_path.is_file():
		raise RatingError(f"{run} has no blind-key.json; make a packet with `blind` first")
	key = json.loads(key_path.read_text())["key"]
	lo, hi = rubric["scale"]["min"], rubric["scale"]["max"]
	crits = [c["id"] for c in rubric["criteria"]]
	out: dict[str, list[dict]] = {}
	seen: set[tuple[str, str, str]] = set()
	for f in files:
		# utf-8-sig: spreadsheet programs often save CSV with a byte-order mark
		with Path(f).open(newline="", encoding="utf-8-sig") as fh:
			for row in csv.DictReader(fh):
				blind = (row.get("blind_id") or "").strip()
				if blind not in key:
					continue  # another run's item in a shared packet
				rater = (row.get("rater_id") or "").strip()
				kind = (row.get("rater_type") or "").strip().lower()
				if not rater or kind not in ("human", "model"):
					raise RatingError(f"{f}: row for {blind} needs rater_id and rater_type human|model")
				scores = {}
				for c in crits:
					try:
						v = float(row[c])
					except (KeyError, TypeError, ValueError):
						raise RatingError(f"{f}: {blind} has no number for {c!r}") from None
					if not lo <= v <= hi:
						raise RatingError(f"{f}: {blind} {c}={v} is outside {lo}-{hi}")
					scores[c] = v
				if (blind, kind, rater) in seen:
					raise RatingError(f"{f}: {rater} rated {blind} more than once; keep one row per rater")
				seen.add((blind, kind, rater))
				out.setdefault(key[blind], []).append({"rater": rater, "type": kind, "scores": scores})
	return out


def _item_means(task: Task, items: list[Item], outputs: list, ratings: dict | None, kind: str):
	rubric = load_rubric(task)
	lo = rubric["scale"]["min"]
	per_item: list[float] = []
	per_rater: dict[str, dict[str, float]] = {}
	complete = True
	for item, out in zip(items, outputs, strict=False):
		if out is None:
			per_item.append(float(lo))
			continue
		rows = [r for r in (ratings or {}).get(item.id, []) if r["type"] == kind]
		raters = {r["rater"] for r in rows}
		if len(raters) < 2:
			complete = False
		if not rows:
			per_item.append(float("nan"))
			continue
		means = [sum(r["scores"].values()) / len(r["scores"]) for r in rows]
		per_item.append(sum(means) / len(means))
		for r, m in zip(rows, means, strict=False):
			per_rater.setdefault(item.id, {})[r["rater"]] = m
	return per_item, per_rater, complete


def primary_from_ratings(task: Task, items: list[Item], outputs: list, ratings: dict | None) -> dict:
	if items and all(out is None for out in outputs):
		# Every item failed, so nothing was rated: each scores the scale minimum by rule.
		lo = float(load_rubric(task)["scale"]["min"])
		return {"value": lo, "source": "automatic", "extra": {"raters": 0}}
	for kind, source in (("human", "human"), ("model", "model_judge")):
		per_item, per_rater, complete = _item_means(task, items, outputs, ratings, kind)
		if complete and per_item and not any(math.isnan(v) for v in per_item):
			raters = {r for d in per_rater.values() for r in d}
			extra = {
				"rater_agreement_alpha": M.krippendorff_alpha_interval(per_rater),
				"raters": len(raters),
				"rater_type": kind,
			}
			by_output = _by_output(task, items, outputs, ratings, kind)
			if by_output:
				extra["rubric_score_by_output"] = by_output
			return {"value": sum(per_item) / len(per_item), "source": source, "extra": extra}
	return {"value": None, "source": "not_measured", "extra": {}}


def _by_output(task: Task, items: list[Item], outputs: list, ratings: dict | None, kind: str) -> dict:
	"""Mean rubric score per output type, for rubrics whose criteria name an ``output``
	(tasks that produce several kinds of output). A failed item scores the scale minimum."""
	rubric = load_rubric(task)
	groups: dict[str, list[str]] = {}
	for c in rubric["criteria"]:
		if c.get("output"):
			groups.setdefault(str(c["output"]), []).append(c["id"])
	out = {}
	lo = float(rubric["scale"]["min"])
	for name, crits in sorted(groups.items()):
		vals = []
		for item, o in zip(items, outputs, strict=False):
			rows = [r for r in (ratings or {}).get(item.id, []) if r["type"] == kind]
			if o is None or not rows:
				vals.append(lo)
				continue
			vals.append(sum(sum(r["scores"][c] for c in crits) / len(crits) for r in rows) / len(rows))
		out[name] = sum(vals) / len(vals) if vals else None
	return out


def rating_interval(task: Task, items: list[Item], outputs: list, ratings: dict | None, seed: int):
	rated = primary_from_ratings(task, items, outputs, ratings)
	if rated["value"] is None:
		return None
	kind = rated["extra"].get("rater_type")
	if kind is None:  # every item failed, so every item sits at the scale minimum
		return [rated["value"], rated["value"]]
	per_item, _, _ = _item_means(task, items, outputs, ratings, kind)
	rng = Rng(seed)
	n = len(per_item)
	draws = []
	for _ in range(1000):
		idx = [min(n - 1, int(rng.random() * n)) for _ in range(n)]
		draws.append(sum(per_item[i] for i in idx) / n)
	draws.sort()
	return [M.percentile(draws, 0.025), M.percentile(draws, 0.975)]
