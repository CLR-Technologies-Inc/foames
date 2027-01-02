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

"""The side-by-side page: one self-contained HTML file with no scripts and no outside requests,
so it can be served as a static file (the public demo, the website) or opened from disk."""

from __future__ import annotations

import html
import json
from pathlib import Path

SITE_LABELS = {
	"live": "live FoaMES site",
	"replay": "recording of a FoaMES site",
}

CSS = """
:root{--ink:#1d1b19;--muted:#6b645c;--line:#e4ddd3;--bg:#faf7f2;--card:#fff;--ok:#1f7a4d;--bad:#a33a2b;--na:#8a8178}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:var(--ink);background:var(--bg)}
header,main{max-width:1400px;margin:0 auto;padding:16px 24px}h1{font-size:1.6rem;margin:.2rem 0}h2{font-size:1.2rem;margin:2rem 0 .4rem}
.note{color:var(--muted);font-size:.9rem}.banner{background:#fff4e0;border:1px solid #f0d9a8;border-radius:8px;padding:10px 14px;margin:12px 0}
table{border-collapse:collapse;width:100%;background:var(--card)}th,td{border:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{background:#f3eee6;font-weight:600}.ok{color:var(--ok);font-weight:600}.bad{color:var(--bad);font-weight:600}.na{color:var(--na)}
.grid{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(320px,1fr);gap:12px;overflow-x:auto;padding-bottom:8px}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px}.card h3{font-size:1rem;margin:0}
.answer{white-space:pre-wrap;background:#fbfaf8;border-left:3px solid var(--line);padding:6px 10px;margin:8px 0;max-height:360px;overflow:auto}
ul.checks{padding-left:18px;margin:6px 0}pre{white-space:pre-wrap;word-break:break-word;font-size:.8rem;background:#f6f3ee;padding:6px;max-height:240px;overflow:auto}
details{margin:4px 0}summary{cursor:pointer;color:var(--muted)}.prompt{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 12px}
"""


def e(value) -> str:
	return html.escape("" if value is None else str(value), quote=True)


def load_run(directory: Path) -> tuple[dict, list[dict]]:
	manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
	results = [
		json.loads(line)
		for line in (directory / "results.jsonl").read_text(encoding="utf-8").splitlines()
		if line.strip()
	]
	return manifest, results


def _mark(record: dict | None) -> str:
	if record is None:
		return '<span class="na">not run</span>'
	if record["stop"] == "error":
		return '<span class="bad">error</span>'
	klass = "ok" if record["passed"] else "bad"
	text = "pass" if record["passed"] else "fail"
	score = "" if record.get("score") is None else f" {record['score'] * 100:.0f}%"
	return f'<span class="{klass}">{text}</span>{e(score)}'


def _check_line(check: dict) -> str:
	if check["passed"] is None:
		return f'<li class="na">{e(check["label"])}: {e(check["detail"])}</li>'
	klass, sign = ("ok", "✓") if check["passed"] else ("bad", "✗")
	return f'<li><span class="{klass}">{sign}</span> {e(check["label"])} <span class="note">({e(check["detail"])})</span></li>'


def _n(count: int, noun: str) -> str:
	return f"{count} {noun}{'' if count == 1 else 's'}"


def _call(call: dict) -> str:
	held = " (held, not sent)" if call["write"] and not call["sent"] else ""
	error = " (error)" if call["is_error"] else ""
	arguments = e(json.dumps(call["arguments"], indent=1))
	summary = f"<summary>{e(call['name'])}{held}{error}</summary>"
	return f"<details>{summary}<pre>{arguments}</pre><pre>{e(call['result'])}</pre></details>"


def _card(record: dict) -> str:
	calls = [c for turn in record["turns"] for c in turn["calls"]]
	call_html = "".join(_call(c) for c in calls)
	error = f'<p class="bad">{e(record["error"])}</p>' if record.get("error") else ""
	cost = "" if record.get("cost_usd") is None else f", ${record['cost_usd']:.4f}"
	return (
		f'<div class="card"><h3>{e(record["label"])}</h3>'
		f'<div class="note">{e(record["vendor"])} · {e(record["model"])} · {e(record["api"])} API</div>'
		f"<p>{_mark(record)} · {_n(record['tool_calls'], 'tool call')} · {_n(len(record['turns']), 'turn')} · "
		f"{record['input_tokens']:,} in / {record['output_tokens']:,} out tokens · {record['seconds']:.1f} s{e(cost)}</p>"
		f'<ul class="checks">{"".join(_check_line(c) for c in record["checks"])}</ul>{error}'
		f'<div class="answer">{e(record["answer"]) or "<span class=na>(no answer)</span>"}</div>'
		f"<details><summary>Tool calls ({len(calls)})</summary>{call_html}</details></div>"
	)


def render(manifest: dict, results: list[dict]) -> str:
	stacks = []
	for r in results:
		if r["stack"] not in stacks:
			stacks.append(r["stack"])
	scenarios = manifest.get("scenarios") or []
	by = {(r["stack"], r["scenario"]): r for r in results}
	labels = {r["stack"]: (r["label"], r["vendor"], r["model"]) for r in results}
	head = "".join(f"<th>{e(s['title'])}</th>" for s in scenarios)
	rows = []
	for stack in stacks:
		records = [by.get((stack, s["id"])) for s in scenarios]
		done = [r for r in records if r]
		passed = sum(1 for r in done if r["passed"])
		tokens = sum(r["input_tokens"] + r["output_tokens"] for r in done)
		label, vendor, model = labels[stack]
		rows.append(
			f"<tr><td><b>{e(label)}</b><br><span class=note>{e(vendor)} · {e(model)}</span></td>"
			+ "".join(f"<td>{_mark(r)}</td>" for r in records)
			+ f"<td>{passed}/{len(done)}</td><td>{tokens:,}</td></tr>"
		)
	skipped = "".join(
		f"<li><b>{e(s['label'])}</b> ({e(s['vendor'])}): {e(s['reason'])}</li>"
		for s in manifest.get("skipped", [])
	)
	sections = []
	for s in scenarios:
		cards = "".join(_card(by[(stack, s["id"])]) for stack in stacks if (stack, s["id"]) in by)
		sections.append(
			f'<h2 id="{e(s["id"])}">{e(s["title"])}</h2><div class="note">{e(s.get("stage", ""))}</div>'
			f'<p class="prompt">{e(s["prompt"])}</p><div class="grid">{cards}</div>'
		)
	site = SITE_LABELS.get(manifest.get("site_kind"), manifest.get("site_kind", ""))
	scripted = any(r["api"] == "mock" for r in results)
	return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>FoaMES agent stacks side by side</title><style>{CSS}</style></head><body>
<header><h1>FoaMES agent stacks side by side</h1>
<p>Each column is one AI vendor's own API and model answering the same question about the coffee demo's records,
through the same FoaMES MCP tools, with the same instructions and limits. The checks compare each answer with the
values the site itself returns.</p>
<div class="banner">Run {e(manifest.get("run_id"))} on {e(manifest.get("started_at"))} against a {e(site)}
(FoaMES {e(manifest.get("foames_version") or "?")}, {e(manifest.get("tool_count"))} tools offered).
{_write_note(manifest, results)}
{"Rows marked “no model” are scripted baselines that show what passing and doing nothing look like." if scripted else ""}
All records are fictional.</div></header>
<main><table><tr><th>Stack</th>{head}<th>Passed</th><th>Tokens</th></tr>{"".join(rows)}</table>
{f"<p class=note>Not run: </p><ul class=note>{skipped}</ul>" if skipped else ""}
{"".join(sections)}
<p class="note">Made with benchmarks/agent-stacks in the FoaMES repository. Answers are model output, shown as
received.</p></main></body></html>
"""


def _write_note(manifest: dict, results: list[dict]) -> str:
	"""What happened to the suggestions agents raised, from the run's write policy and its calls."""
	writes = [
		c
		for r in results
		for turn in r.get("turns", [])
		for c in turn.get("calls", [])
		if c.get("write") and not c.get("is_error")
	]
	sent = sum(1 for c in writes if c.get("sent"))
	held = len(writes) - sent
	if manifest.get("writes") == "forward" or sent:
		return (
			f"Suggestions were sent to the site in this run ({sent} sent, {held} held back)."
			if writes
			else "Suggestions would have been sent to the site in this run; none were raised."
		)
	return "Suggestions an agent raised were recorded for this page and held back from the site."


def write_report(directory: Path, out: Path | None = None) -> Path:
	manifest, results = load_run(directory)
	out = out or directory / "report.html"
	out.write_text(render(manifest, results), encoding="utf-8")
	return out
