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

"""The report generator: Markdown and JSON from result.json files.

Each task gets its own table; unlike metrics are never combined into an overall score. Every
row shows the trivial baseline next to the model, the failure count next to the score, and the
source of the score (automatic, human raters, or a model judge). Unpublishable results (mock
adapter, surrogate voice, a dataset that does not match its manifest, a missing model revision,
a partial split) are left out unless asked for, and then carry their reasons.
"""

from __future__ import annotations

import json
from pathlib import Path

from foames_ai_tasks import results as R
from foames_ai_tasks.task import NOTICE


def _fmt(v, digits=4) -> str:
	if v is None:
		return "not measured"
	return f"{v:.{digits}g}" if abs(v) < 1e4 else f"{v:.0f}"


def _score(s: dict) -> str:
	if s["value"] is None:
		return "not measured"
	text = _fmt(s["value"])
	if s.get("ci95"):
		text += f" [{_fmt(s['ci95'][0])}, {_fmt(s['ci95'][1])}]"
	if s["source"] == "model_judge":
		text += " (model judge)"
	elif s["source"] == "human":
		text += " (human raters)"
	return text


def collect(paths: list[Path]) -> list[dict]:
	found = []
	for p in paths:
		p = Path(p)
		files = [p] if p.is_file() else sorted(p.rglob("result.json"))
		for f in files:
			found.append({"path": str(f), "result": R.read_result(f)})
	return found


def build(paths: list[Path], include_unpublishable: bool = False) -> tuple[str, dict]:
	entries = collect(paths)
	kept = [e for e in entries if include_unpublishable or e["result"]["publishable"]]
	# One table per task version and dataset: rows compare only on the same data and split. A
	# speech task run with two different voices has two datasets, and so two tables.
	groups: dict[tuple, list[dict]] = {}
	for e in kept:
		r = e["result"]
		key = (r["task"]["id"], r["task"]["version"], r["dataset"]["sha256"], r["dataset"]["split"])
		groups.setdefault(key, []).append(r)
	per_task: dict[str, int] = {}
	for key in groups:
		per_task[key[0]] = per_task.get(key[0], 0) + 1
	lines = [
		"# FoaMES AI task suite results",
		"",
		f"> {NOTICE}",
		"",
		"Each task is reported on its own. Scores are not combined across tasks. Intervals are 95%",
		"bootstrap intervals over items. Failed and refused items are scored as failures and counted.",
		"",
	]
	if not kept:
		lines += ["No publishable results were found.", ""]
	skipped = len(entries) - len(kept)
	if skipped:
		lines += [
			f"{skipped} unpublishable result(s) were left out (rerun with --include-unpublishable to list them).",
			"",
		]
	summary = {"notice": NOTICE, "tasks": {}}
	for key in sorted(groups):
		task_id = key[0]
		rows = groups[key]
		first = rows[0]
		prim = first["scores"]["primary"]
		arrow = "higher is better" if prim["higher_is_better"] else "lower is better"
		heading = f"## {task_id} (v{first['task']['version']})"
		if per_task[task_id] > 1:
			heading += f", dataset {first['dataset']['sha256'][:12]}, split {first['dataset']['split']}"
		lines += [
			heading,
			"",
			" ".join(
				(
					f"Dataset {first['dataset']['id']} v{first['dataset']['version']}, split {first['dataset']['split']},",
					f"{first['dataset']['items']} items, sha256 `{first['dataset']['sha256'][:12]}`,",
					f"license {first['dataset']['license']}. Primary metric: {prim['metric']} ({arrow}).",
				)
			),
			"",
		]
		sec_names = [s["metric"] for s in first["scores"]["secondary"]]
		header = [
			"Model",
			"Revision",
			prim["metric"],
			f"Baseline ({first['baseline']['name']})",
			*sec_names,
			"Failures",
			"Latency median / p95 (ms)",
			"Peak memory (MB)",
			"Cost (USD)",
			"Date",
		]
		lines.append("| " + " | ".join(header) + " |")
		lines.append("|" + "---|" * len(header))
		for r in sorted(rows, key=lambda r: (r["model"]["name"], r["date"])):
			f = r["failures"]
			fail = f"{f['count']} of {r['dataset']['items']} ({f['refused']} refused, {f['malformed']} malformed, {f['error']} errors)"
			lat = r["latency_ms"]
			cost = r["cost_usd"]
			cells = [
				r["model"]["name"]
				+ (
					""
					if r["publishable"]
					else " (unpublishable: " + "; ".join(r.get("unpublishable_reasons", [])) + ")"
				),
				r["model"]["revision"] or "unknown",
				_score(r["scores"]["primary"]),
				_score(r["baseline"]["primary"]),
				*[_score(s) for s in r["scores"]["secondary"]],
				fail,
				f"{_fmt(lat['median'])} / {_fmt(lat['p95'])}",
				_fmt(r["peak_memory_mb"]["value"]),
				_fmt(cost["value"]) if cost["known"] else "unknown",
				r["date"][:10],
			]
			lines.append("| " + " | ".join(c.replace("|", "/") for c in cells) + " |")
		alpha = [
			r["extra"].get("rater_agreement_alpha")
			for r in rows
			if r.get("extra", {}).get("rater_agreement_alpha") is not None
		]
		if alpha:
			lines += [
				"",
				"Rater agreement (Krippendorff's alpha, interval): "
				+ ", ".join(_fmt(a, 3) for a in alpha)
				+ ".",
			]
		lines.append("")
		summary["tasks"].setdefault(task_id, []).extend(
			{
				"task_version": r["task"]["version"],
				"dataset_sha256": r["dataset"]["sha256"],
				"split": r["dataset"]["split"],
				"model": r["model"],
				"primary": r["scores"]["primary"],
				"baseline": r["baseline"]["primary"],
				"failures": r["failures"]["count"],
				"publishable": r["publishable"],
			}
			for r in rows
		)
	return "\n".join(lines).rstrip() + "\n", summary


def write(paths: list[Path], out: Path, include_unpublishable: bool = False) -> None:
	text, summary = build(paths, include_unpublishable)
	out.parent.mkdir(parents=True, exist_ok=True)
	out.write_text(text, encoding="utf-8")
	out.with_suffix(".json").write_text(
		json.dumps(summary, indent=1, sort_keys=True) + "\n", encoding="utf-8"
	)
