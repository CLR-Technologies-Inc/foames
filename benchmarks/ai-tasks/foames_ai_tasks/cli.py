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

"""Command line: ``python -m foames_ai_tasks <command>`` or ``foames-ai-tasks <command>``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from foames_ai_tasks import __version__
from foames_ai_tasks.paths import runs_dir


def _kv(values: list[str] | None) -> dict:
	out = {}
	for v in values or []:
		key, sep, val = v.partition("=")
		if not sep:
			raise SystemExit(f"expected key=value, got {v!r}")
		try:
			out[key] = json.loads(val)
		except json.JSONDecodeError:
			out[key] = val
	return out


def cmd_list(args) -> int:
	from foames_ai_tasks import task as T

	rows = []
	for tid in T.list_ids():
		t = T.load(tid)
		rows.append((t.spec["family"], tid, t.spec["version"], t.primary, t.scoring))
	for fam, tid, ver, prim, scoring in sorted(rows):
		print(f"{fam:20} {tid:34} {ver:7} {prim:28} {scoring}")
	print(f"{len(rows)} tasks")
	return 0


def cmd_show(args) -> int:
	from foames_ai_tasks import task as T

	t = T.load(args.task)
	print(json.dumps({"task": t.spec, "manifest": t.manifest}, indent=1))
	return 0


def cmd_generate(args) -> int:
	from foames_ai_tasks import dataset as D
	from foames_ai_tasks import task as T

	ids = args.tasks or T.list_ids()
	status = 0
	for tid in ids:
		t = T.load(tid)
		root, info = D.materialize(t, voice=args.voice, force=args.force)
		want = D.expected_hash(t, args.voice)
		flag = "matches manifest" if want == info["sha256"] else f"manifest has {want}"
		print(f"{tid}: {info['items']} sha256 {info['sha256']} ({flag}) -> {root}")
		if want != info["sha256"] and args.voice == D.DEFAULT_VOICE:
			if args.record:
				_record_hash(t, info["sha256"])
				print(
					f"  recorded in {t.folder.name}/manifest.yaml; bump the dataset version if the data changed"
				)
			else:
				status = 1
	return status


def _record_hash(task, sha: str) -> None:

	path = task.folder / "manifest.yaml"
	text = path.read_text(encoding="utf-8")
	nested = isinstance(task.manifest.get("sha256"), dict)
	lines = text.split("\n")
	n = 0
	for i, line in enumerate(lines):  # a plain line scan: the manifest keeps the hash on one line
		if nested and line.lstrip().startswith("surrogate:") and line[:1] == " ":
			lines[i] = line[: len(line) - len(line.lstrip())] + f"surrogate: {sha}"
		elif not nested and line.startswith("sha256:"):
			lines[i] = f"sha256: {sha}"
		else:
			continue
		n = 1
		break
	text = "\n".join(lines)
	if n != 1:
		raise SystemExit(f"{path}: no sha256 line to update")
	path.write_text(text, encoding="utf-8", newline="\n")


def cmd_validate(args) -> int:
	from foames_ai_tasks import validate as VAL

	reports = VAL.validate_suite(args.tasks or None, keep=Path(args.keep) if args.keep else None)
	bad = [r for r in reports if not r["ok"]]
	for r in reports:
		mark = "ok  " if r["ok"] else "FAIL"
		print(f"{mark} {r['task']:34} {r.get('seconds', 0):7.1f}s")
		for p in r["problems"]:
			print(f"     - {p}")
	if args.out:
		Path(args.out).parent.mkdir(parents=True, exist_ok=True)
		Path(args.out).write_text(json.dumps(reports, indent=1, sort_keys=True) + "\n")
	print(f"{len(reports) - len(bad)} of {len(reports)} tasks valid")
	return 1 if bad else 0


def cmd_run(args) -> int:
	from foames_ai_tasks import runner

	out = (
		Path(args.out)
		if args.out
		else runs_dir() / f"{args.task}-{args.adapter.replace(':', '_').replace('/', '_')[:40]}"
	)
	judges = _kv(args.judge)
	result = runner.run_task(
		args.task,
		args.adapter,
		out,
		split=args.split,
		settings=_kv(args.setting),
		seed=args.seed,
		voice=args.voice,
		judges=judges,
		limit=args.limit,
		timeout_s=args.timeout,
		adapter_options=_kv(args.option),
	)
	_print_result(result, out)
	return 0


def _print_result(result: dict, out: Path) -> None:
	p = result["scores"]["primary"]
	b = result["baseline"]["primary"]
	print(
		f"{result['task']['id']}: {p['metric']} = {p['value']} {p['ci95']} ({p['source']}); baseline {b['value']}"
	)
	print(
		f"failures: {result['failures']['count']} of {result['dataset']['items']}; publishable: {result['publishable']}"
	)
	for reason in result.get("unpublishable_reasons", []):
		print(f"  - {reason}")
	print(f"result: {out / 'result.json'}")


def cmd_score(args) -> int:
	from foames_ai_tasks import runner

	out = Path(args.run)
	result = runner.score_run(out, [Path(f) for f in args.ratings] if args.ratings else None)
	_print_result(result, out)
	return 0


def cmd_blind(args) -> int:
	from foames_ai_tasks import ratings as RT
	from foames_ai_tasks import task as T

	runs = [Path(r) for r in args.runs]
	tasks = {json.loads((r / "run.json").read_text())["task"] for r in runs}
	if len(tasks) != 1:
		raise SystemExit("a packet holds runs of one task")
	info = RT.make_packet(T.load(tasks.pop()), runs, Path(args.out), seed=args.seed)
	print(f"{info['items']} items in {info['packet']}; give raters the packet folder, never the run folders")
	return 0


def cmd_report(args) -> int:
	from foames_ai_tasks import report

	report.write([Path(p) for p in args.results], Path(args.out), args.include_unpublishable)
	print(f"wrote {args.out}")
	return 0


def cmd_scan(args) -> int:
	from foames_ai_tasks import dataset as D
	from foames_ai_tasks import scan as SC
	from foames_ai_tasks import task as T

	found = []
	for tid in args.tasks or T.list_ids():
		t = T.load(tid)
		root, _ = D.materialize(t)
		found += SC.scan_tree(t.folder, t.folder.parent) + SC.scan_tree(root, root.parent)
	for f in found:
		print(f"{f.path}:{f.line}: {f.kind}: {f.text!r}")
	print(f"{len(found)} finding(s)")
	return 1 if found else 0


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser(prog="foames-ai-tasks", description="FoaMES AI task suite")
	parser.add_argument("--version", action="version", version=__version__)
	sub = parser.add_subparsers(dest="command", required=True)

	sub.add_parser("list", help="the tasks").set_defaults(fn=cmd_list)
	p = sub.add_parser("show", help="one task's definition and manifest")
	p.add_argument("task")
	p.set_defaults(fn=cmd_show)

	p = sub.add_parser("generate", help="generate datasets and compare their hashes with the manifests")
	p.add_argument("tasks", nargs="*")
	p.add_argument("--voice", default="surrogate", help="surrogate or cmd:<tts command> (speech tasks)")
	p.add_argument("--force", action="store_true")
	p.add_argument(
		"--record", action="store_true", help="write the generated hash into manifest.yaml (maintainers)"
	)
	p.set_defaults(fn=cmd_generate)

	p = sub.add_parser("validate", help="validate the whole suite (or some tasks) with the mock adapter")
	p.add_argument("tasks", nargs="*")
	p.add_argument("--out", help="write the validation report as JSON")
	p.add_argument("--keep", help="keep the validation runs in this folder")
	p.set_defaults(fn=cmd_validate)

	p = sub.add_parser("run", help="run one task against an adapter")
	p.add_argument("task")
	p.add_argument("--adapter", required=True, help="cmd:<command>, py:<module>:<Class> or mock[:mode]")
	p.add_argument("--out")
	p.add_argument("--split", choices=["dev", "test"])
	p.add_argument("--setting", action="append", help="key=value recorded in the result (temperature=0 ...)")
	p.add_argument("--option", action="append", help="key=value passed to a py: adapter's constructor")
	p.add_argument("--seed", type=int, default=0)
	p.add_argument("--voice", default="surrogate")
	p.add_argument("--judge", action="append", help="role=adapter spec, e.g. asr=cmd:./my-asr")
	p.add_argument("--limit", type=int, help="first N items only (the result is unpublishable)")
	p.add_argument("--timeout", type=float, help="seconds per adapter call")
	p.set_defaults(fn=cmd_run)

	p = sub.add_parser("score", help="rescore a run folder from its predictions (and ratings)")
	p.add_argument("run")
	p.add_argument("--ratings", nargs="*")
	p.set_defaults(fn=cmd_score)

	p = sub.add_parser("blind", help="make a blinded rating packet from runs of one rated task")
	p.add_argument("runs", nargs="+")
	p.add_argument("--out", required=True)
	p.add_argument("--seed", type=int, default=0)
	p.set_defaults(fn=cmd_blind)

	p = sub.add_parser("report", help="Markdown and JSON report from result.json files or folders")
	p.add_argument("results", nargs="+")
	p.add_argument("--out", default="report.md")
	p.add_argument("--include-unpublishable", action="store_true")
	p.set_defaults(fn=cmd_report)

	p = sub.add_parser("scan", help="secret and personal-data scan of task folders and datasets")
	p.add_argument("tasks", nargs="*")
	p.set_defaults(fn=cmd_scan)

	args = parser.parse_args(argv)
	return int(args.fn(args) or 0)


if __name__ == "__main__":
	sys.exit(main())
