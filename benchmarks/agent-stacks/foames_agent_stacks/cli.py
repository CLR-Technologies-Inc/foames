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

"""`python -m foames_agent_stacks list | models | run | report | validate`."""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from foames_agent_stacks import __version__
from foames_agent_stacks.http import HttpError
from foames_agent_stacks.providers import MissingCredential, ProviderError, make_provider
from foames_agent_stacks.report import write_report
from foames_agent_stacks.runner import run_scenario
from foames_agent_stacks.scenarios import ground_truth, load_scenarios
from foames_agent_stacks.site import McpSite, Recorder, ReplaySite, SiteError
from foames_agent_stacks.toolbox import Toolbox

ROOT = Path(__file__).resolve().parents[1]
STACKS = ROOT / "stacks.json"
SCENARIOS = ROOT / "scenarios"
FIXTURE = ROOT / "tests" / "fixtures" / "coffee-synthetic.json"


def load_stacks(path: Path = STACKS) -> list[dict]:
	stacks = json.loads(path.read_text(encoding="utf-8"))["stacks"]
	ids = [s["id"] for s in stacks]
	if len(ids) != len(set(ids)):
		raise ValueError("stack ids must be unique")
	return stacks


def choose(items: list[dict], wanted: str | None, default) -> list[dict]:
	if not wanted or wanted == "all":
		return [i for i in items if default(i)]
	names = [w.strip() for w in wanted.split(",") if w.strip()]
	known = {i["id"]: i for i in items}
	missing = [n for n in names if n not in known]
	if missing:
		raise SystemExit(f"unknown: {', '.join(missing)} (known: {', '.join(known)})")
	return [known[n] for n in names]


def has_key(stack: dict, env=os.environ) -> bool:
	return stack["api"] == "mock" or not stack.get("key_env") or bool(env.get(stack["key_env"]))


def cmd_list(opts) -> int:
	for stack in load_stacks(opts.stacks_file):
		key = stack.get("key_env") or "no key"
		state = "ready" if has_key(stack) else "key missing"
		print(f"{stack['id']:24} {stack['vendor']:26} api={stack['api']:9} {key:20} {state}")
	print()
	for scenario in load_scenarios(opts.scenarios_dir):
		print(f"{scenario['id']:22} {scenario['title']}")
	return 0


def cmd_models(opts) -> int:
	status = 0
	for stack in choose(load_stacks(opts.stacks_file), opts.stacks, lambda s: s["api"] != "mock"):
		provider = make_provider(stack, os.environ)
		try:
			print(f"{stack['id']:24} {provider.resolve_model()}")
		except (ProviderError, HttpError) as e:
			print(f"{stack['id']:24} -- {e}")
			status = 1
	return status


def open_site(opts):
	if opts.replay:
		return ReplaySite.load(Path(opts.replay)), f"recording {Path(opts.replay).name}"
	login = opts.login or os.environ.get(opts.login_env or "", "")
	key, secret = os.environ.get(opts.api_key_env), os.environ.get(opts.api_secret_env)
	site = McpSite(
		opts.site,
		api_key=key,
		api_secret=secret,
		login=tuple(login.split(":", 1)) if login and not (key and secret) else None,
	)
	host = urllib.parse.urlsplit(opts.site).hostname or ""
	return Recorder(site, source=host), host


def cmd_run(opts) -> int:
	scenarios = choose(load_scenarios(opts.scenarios_dir), opts.scenarios, lambda s: True)
	stacks = choose(
		load_stacks(opts.stacks_file),
		opts.stacks,
		lambda s: s["api"] != "mock" and (opts.with_local or s.get("runs_on") != "ollama"),
	)
	started = datetime.now(timezone.utc)
	run_id = opts.run_id or started.strftime("%Y%m%dT%H%M%SZ")
	out = Path(opts.out or ROOT / "runs" / run_id)
	out.mkdir(parents=True, exist_ok=True)
	try:
		site, source = open_site(opts)
		info = site.initialize()
		tools = site.list_tools()
	except SiteError as e:
		print(f"site: {e}", file=sys.stderr)
		return 2
	truths, problems = {}, {}
	for scenario in scenarios:
		truths[scenario["id"]], found = ground_truth(site, scenario)
		if found:
			problems[scenario["id"]] = found
			print(f"ground truth for {scenario['id']}: {'; '.join(found)}", file=sys.stderr)
	manifest = {
		"run_id": run_id,
		"runner": __version__,
		"started_at": started.isoformat(timespec="seconds"),
		"site_kind": site.kind,
		"site": source,
		"foames_version": (info.get("serverInfo") or {}).get("version"),
		"tool_count": len(tools),
		"writes": opts.writes,
		"scenarios": [{k: s.get(k) for k in ("id", "title", "stage", "prompt", "writes")} for s in scenarios],
		"stacks": [],
		"skipped": [],
		"ground_truth_problems": problems,
	}
	results_path = out / "results.jsonl"
	results_path.write_text("", encoding="utf-8")
	instructions = info.get("instructions") or ""
	for stack in stacks:
		provider = make_provider(stack, os.environ)
		skip = {
			"id": stack["id"],
			"label": stack.get("label", stack["id"]),
			"vendor": stack.get("vendor", ""),
		}
		if not has_key(stack):
			manifest["skipped"].append({**skip, "reason": f"no {stack['key_env']} in the environment"})
			continue
		try:
			model = provider.resolve_model()
		except (MissingCredential, ProviderError, HttpError) as e:
			manifest["skipped"].append({**skip, "reason": str(e)[:300]})
			continue
		manifest["stacks"].append(
			{**skip, "api": stack["api"], "model": model, "stack": stack.get("stack", "")}
		)
		for scenario in scenarios:
			toolbox = Toolbox(
				site, tools, allowed_writes=tuple(scenario.get("writes") or ()), writes=opts.writes
			)
			record = run_scenario(
				stack, provider, toolbox, scenario, truths[scenario["id"]], instructions, site.kind
			)
			with results_path.open("a", encoding="utf-8") as f:
				f.write(json.dumps(record, sort_keys=True) + "\n")
			mark = "pass" if record["passed"] else record["stop"] if record["stop"] != "answer" else "fail"
			print(f"{stack['id']:24} {scenario['id']:22} {mark:10} {record['seconds']:7.1f}s {model}")
	if isinstance(site, ReplaySite):
		manifest["replay_misses"] = len(site.misses)
	(out / "ground_truth.json").write_text(
		json.dumps(truths, indent=1, sort_keys=True) + "\n", encoding="utf-8"
	)
	(out / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
	if isinstance(site, Recorder):
		site.save(out / "recording.json")
	report = write_report(out)
	print(f"report: {report}")
	return 0


def cmd_report(opts) -> int:
	print(write_report(Path(opts.run), Path(opts.out) if opts.out else None))
	return 0


def cmd_validate(opts) -> int:
	"""Replay the bundled fixture with the scripted agents: the reference must pass every scenario
	and the no-op must fail every one. Proves each scenario can be passed and is not free."""
	out = Path(opts.out or ROOT / "runs" / "validate")
	run = argparse.Namespace(
		**{
			**vars(opts),
			"replay": str(opts.fixture),
			"site": None,
			"stacks": "mock-reference,mock-noop",
			"scenarios": None,
			"out": str(out),
			"run_id": "validate",
			"writes": "dry-run",
			"with_local": False,
			"login": None,
			"login_env": None,
			"api_key_env": "",
			"api_secret_env": "",
		}
	)
	code = cmd_run(run)
	if code:
		return code
	results = [json.loads(line) for line in (out / "results.jsonl").read_text(encoding="utf-8").splitlines()]
	bad = [
		f"{r['stack']} {r['scenario']}: passed={r['passed']}"
		for r in results
		if (r["stack"] == "mock-reference") != bool(r["passed"])
	]
	for line in bad:
		print("validate:", line, file=sys.stderr)
	print("validate:", "ok" if not bad else f"{len(bad)} problem(s)")
	return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser(prog="foames_agent_stacks", description=__doc__)
	parser.add_argument("--stacks-file", type=Path, default=STACKS)
	parser.add_argument("--scenarios-dir", type=Path, default=SCENARIOS)
	sub = parser.add_subparsers(dest="command", required=True)
	sub.add_parser("list", help="stacks (and whether their key is set) and scenarios")
	models = sub.add_parser("models", help="the model each stack would use today (asks each vendor)")
	models.add_argument("--stacks")
	run = sub.add_parser("run", help="run stacks on scenarios against a site or a recording")
	where = run.add_mutually_exclusive_group(required=True)
	where.add_argument("--site", help="FoaMES site URL, for example http://127.0.0.1:8080")
	where.add_argument("--replay", help="a recording.json from an earlier live run")
	run.add_argument("--api-key-env", default="FOAMES_API_KEY")
	run.add_argument("--api-secret-env", default="FOAMES_API_SECRET")
	run.add_argument(
		"--login-env", default="FOAMES_LOGIN", help="variable holding user:password for a desk login"
	)
	run.add_argument("--login", help="user:password (the public demo's shared login is demo:demo)")
	run.add_argument("--stacks", help="comma-separated stack ids, or all (default: every hosted stack)")
	run.add_argument("--with-local", action="store_true", help="include the Ollama stacks in all")
	run.add_argument("--scenarios", help="comma-separated scenario ids (default all)")
	run.add_argument("--writes", choices=["dry-run", "forward", "refuse"], default="dry-run")
	run.add_argument("--out")
	run.add_argument("--run-id")
	report = sub.add_parser("report", help="rebuild report.html for a run directory")
	report.add_argument("run")
	report.add_argument("--out")
	validate = sub.add_parser("validate", help="scripted reference passes and no-op fails, on the fixture")
	validate.add_argument("--fixture", type=Path, default=FIXTURE)
	validate.add_argument("--out")
	opts = parser.parse_args(argv)
	return {
		"list": cmd_list,
		"models": cmd_models,
		"run": cmd_run,
		"report": cmd_report,
		"validate": cmd_validate,
	}[opts.command](opts)
