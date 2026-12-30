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

"""Running a task against an adapter and writing the run folder.

A run folder holds

    run.json            what was run: task, dataset root and hash, adapter, model, settings
    predictions.jsonl   one record per item: status, output, error, latency, cost
    outputs/<item>/     files the adapter generated
    baseline/<item>/    files the baseline generated
    result.json         the scored result (see results.py)

``score_run`` recomputes result.json from run.json and predictions.jsonl alone, so the same
predictions always give the same scores, and ratings can be added later.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import platform
import shutil
import sys
import time
import tracemalloc
from pathlib import Path
from typing import Any

from foames_ai_tasks import __version__
from foames_ai_tasks import adapters as A
from foames_ai_tasks import dataset as D
from foames_ai_tasks import metrics as M
from foames_ai_tasks import results as R
from foames_ai_tasks import schema as jsonschema
from foames_ai_tasks import scoring as S
from foames_ai_tasks import task as T
from foames_ai_tasks import voice as V

DEFAULT_JUDGES = {"asr": "mock:surrogate-asr"}


def hardware() -> dict:
	return {
		"platform": platform.platform(),
		"machine": platform.machine(),
		"processor": platform.processor() or None,
		"cpu_count": os.cpu_count(),
		"python": platform.python_version(),
	}


def _now() -> str:
	return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _view(value: Any) -> Any:
	return json.loads(json.dumps(value))


def _normalise_output(task: T.Task, output: Any, out_dir: Path, run_dir: Path) -> Any:
	"""Make the generated-file paths in an output relative to the run folder.

	A prediction may name only files the adapter wrote for this item, so a path outside the
	item's output folder raises ``Malformed``.
	"""
	locations = jsonschema.path_fields(task.spec["output_schema"])

	def fix(path: str) -> str:
		p = Path(path)
		if not p.is_absolute():
			p = out_dir / p
		try:
			p = p.resolve()
			p.relative_to(out_dir.resolve())
		except (OSError, ValueError):
			raise S.Malformed(f"output path {path!r} is outside this item's output folder") from None
		return p.relative_to(run_dir.resolve()).as_posix()

	return jsonschema.map_paths(output, locations, fix) if locations else output


def run_task(
	task_id: str,
	adapter_spec: str,
	out: Path,
	split: str | None = None,
	settings: dict | None = None,
	seed: int = 0,
	voice: str = D.DEFAULT_VOICE,
	judges: dict | None = None,
	limit: int | None = None,
	timeout_s: float | None = None,
	adapter_options: dict | None = None,
) -> dict:
	task = T.load(task_id)
	split = split or task.spec["split"]
	root, info = D.materialize(task, voice=voice)
	items = D.load_items(root, split)
	if limit:
		items = items[:limit]
	if out.exists() and any(out.iterdir()):
		if not (out / "run.json").is_file():
			raise FileExistsError(f"{out} is not empty and is not a run folder")
		shutil.rmtree(out)
	out.mkdir(parents=True, exist_ok=True)
	timeout_s = float(timeout_s or task.spec.get("timeout_s") or 600)
	in_process = not adapter_spec.startswith("cmd:")
	if in_process:
		tracemalloc.start()
	children_before = _children_peak_mb()  # e.g. voice synthesis while the dataset was made
	adapter = A.open_adapter(adapter_spec, adapter_options, timeout_s=timeout_s)
	if hasattr(adapter, "bind"):
		adapter.bind(task, root, split)
	hello = adapter.hello({"type": "hello", "protocol": A.PROTOCOL, "suite": __version__, "task": task.id})
	model = {"name": str(hello.get("name") or "unknown"), "revision": str(hello.get("revision") or "")}
	input_paths = jsonschema.path_fields(task.spec["input_schema"])
	records = []
	latencies: list[float] = []
	for item in items:
		out_dir = out / "outputs" / S._safe(item.id)
		out_dir.mkdir(parents=True, exist_ok=True)
		rec: dict[str, Any] = {
			"id": item.id,
			"input": _view(item.input),
			"status": "ok",
			"output": None,
			"error": None,
		}
		resolved = D.resolve_input(item.input, root, input_paths)
		elapsed = None
		try:
			if task.kind == "episodic":
				rec.update(_run_episode(task, adapter, item, resolved, latencies))
			else:
				answer = _timed(
					latencies,
					adapter.predict,
					{
						"type": "predict",
						"task": task.id,
						"task_version": task.version,
						"item_id": item.id,
						"input": resolved,
						"input_schema": task.spec["input_schema"],
						"output_schema": task.spec["output_schema"],
						"output_dir": str(out_dir.resolve()),
					},
				)
				elapsed = latencies[-1]
				if answer.get("refused"):
					rec["status"] = "refused"
					rec["error"] = str(answer.get("reason") or "refused")
				elif "error" in answer and "output" not in answer:
					rec["status"] = "error"
					rec["error"] = str(answer["error"])[:500]
				elif "output" not in answer:
					rec["status"] = "malformed"
					rec["error"] = "answer has no output"
				else:
					try:
						rec["output"] = _normalise_output(task, answer["output"], out_dir, out)
					except S.Malformed as exc:
						rec["status"] = "malformed"
						rec["error"] = str(exc)[:500]
				if answer.get("cost_usd") is not None:
					rec["cost_usd"] = answer["cost_usd"]
		except Exception as exc:  # an in-process adapter may raise anything; the item is an error
			if task.kind != "episodic":
				elapsed = latencies[-1]  # _timed records the failed call too
			rec["status"] = "error"
			rec["error"] = (str(exc) if isinstance(exc, A.AdapterError) else f"{type(exc).__name__}: {exc}")[
				:500
			]
			if isinstance(adapter, A.SubprocessAdapter) and adapter.proc.poll() is not None:
				records.append({**rec, "latency_ms": elapsed})
				for rest in items[len(records) :]:
					records.append(
						{
							"id": rest.id,
							"input": _view(rest.input),
							"status": "error",
							"output": None,
							"error": "adapter process had exited",
							"latency_ms": None,
						}
					)
				break
		rec["latency_ms"] = elapsed
		records.append(rec)
	closing = A.close_adapter(adapter)
	memory = _peak_memory(in_process, closing, children_before)
	if in_process:
		tracemalloc.stop()
	_write_predictions(out, records)  # kept even if judging stops the run
	judge_info = _run_judges(task, records, out, judges or {}, timeout_s)
	_write_predictions(out, records)
	costs = [r.get("cost_usd") for r in records]
	if closing.get("cost_usd") is not None:
		cost = {"value": float(closing["cost_usd"]), "known": True}
	elif costs and all(c is not None for c in costs):
		cost = {"value": float(sum(costs)), "known": True}
	else:
		cost = {"value": None, "known": False}
	run = {
		"task": task.id,
		"task_version": task.version,
		"split": split,
		"dataset_root": str(root),
		"dataset": info,
		"voice": voice if D.uses_voice(task) else None,
		"adapter": {"spec": adapter_spec, "version": str(hello.get("adapter_version") or "unknown")},
		"model": model,
		"judges": judge_info,
		"settings": settings or {},
		"seed": int(seed),
		"hardware": {**hardware(), **(hello.get("hardware") or {})},
		"latencies_ms": latencies,
		"peak_memory_mb": memory,
		"cost_usd": cost,
		"date": _now(),
		"limit": limit,
	}
	(out / "run.json").write_text(json.dumps(run, indent=1, sort_keys=True) + "\n", encoding="utf-8")
	return score_run(out)


def _write_predictions(out: Path, records: list[dict]) -> None:
	with (out / "predictions.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
		for rec in records:
			fh.write(json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n")


def _timed(latencies: list[float], call, request: dict) -> dict:
	"""Call the adapter and record its latency, also when the call fails or times out."""
	start = time.perf_counter()
	try:
		return call(request)
	finally:
		latencies.append((time.perf_counter() - start) * 1000)


def _children_peak_mb() -> float | None:
	"""Largest resident set of any finished child process so far, in MB, where the OS reports it."""
	try:
		import resource

		rss = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
	except (ImportError, OSError):
		return None
	return rss / 2**20 if sys.platform == "darwin" else rss / 1024


def _peak_memory(in_process: bool, closing: dict, children_before: float | None = None) -> dict:
	if closing.get("peak_memory_mb") is not None:
		return {"value": float(closing["peak_memory_mb"]), "method": "reported by the adapter"}
	if in_process:
		_, peak = tracemalloc.get_traced_memory()
		return {"value": round(peak / 2**20, 2), "method": "Python allocations in process (tracemalloc)"}
	after = _children_peak_mb()
	if after is None:
		return {"value": None, "method": "not available on this platform"}
	if children_before and after <= children_before:
		# The OS keeps one maximum over all children. When an earlier child (such as a voice
		# command) holds it, the adapter's own peak cannot be told apart.
		return {"value": None, "method": "not separable from earlier child processes (getrusage)"}
	return {"value": round(after, 2), "method": "peak resident set of child processes (getrusage)"}


def _run_episode(task: T.Task, adapter: A.Adapter, item: T.Item, resolved: dict, latencies: list) -> dict:
	env = task.scorer.make_env(item)
	action_schema = task.spec["output_schema"]["properties"]["actions"]["items"]
	max_steps = int(task.spec.get("max_steps") or 500)
	actions = []
	status, error = "ok", None
	while not env.done and len(actions) < max_steps:
		answer = _timed(
			latencies,
			adapter.act,
			{
				"type": "act",
				"task": task.id,
				"task_version": task.version,
				"item_id": item.id,
				"episode_step": len(actions),
				"config": resolved,
				"observation": env.observe(),
				"action_schema": action_schema,
			},
		)
		if answer.get("refused"):
			status, error = "refused", str(answer.get("reason") or "refused")
			break
		if "error" in answer and "action" not in answer:
			status, error = "error", str(answer["error"])[:500]
			break
		action = answer.get("action")
		errors = jsonschema.validate(action, action_schema)
		if errors:
			status, error = "malformed", "; ".join(errors[:3])
			break
		try:
			env.step(action)
		except S.Malformed as exc:
			status, error = "malformed", str(exc)
			break
		actions.append(action)
	return {"status": status, "error": error, "output": {"actions": actions} if status == "ok" else None}


def _run_judges(task: T.Task, records: list[dict], out: Path, chosen: dict, timeout_s: float) -> dict:
	roles = task.spec.get("judges") or []
	info = {}
	for role in roles:
		name = role["role"]
		spec = chosen.get(name) or DEFAULT_JUDGES.get(name)
		pending = [
			rec
			for rec in records
			if rec["status"] == "ok"
			and isinstance(rec["output"].get(role["field"]), str)
			and name not in (rec.get("judges") or {})
		]
		if not pending:
			# Nothing to judge (no usable output, or every answer is saved). The judge is still
			# recorded, so publishability sees which judge the task would use.
			info[name] = {"spec": spec, "name": "not called", "revision": "", "task": role["task"]}
			continue
		judge_task = T.load(role["task"])
		try:
			judge = A.open_adapter(spec, timeout_s=timeout_s)
		except Exception as exc:  # a judge that cannot start leaves the items unjudged
			_judge_failed(info, name, spec, role, pending, exc)
			continue
		try:
			hello = judge.hello(
				{"type": "hello", "protocol": A.PROTOCOL, "suite": __version__, "task": role["task"]}
			)
		except Exception as exc:
			_judge_failed(info, name, spec, role, pending, exc)
			A.close_adapter(judge)
			continue
		info[name] = {
			"spec": spec,
			"name": str(hello.get("name") or "unknown"),
			"revision": str(hello.get("revision") or ""),
			"task": role["task"],
		}
		for rec in pending:
			path = (out / rec["output"][role["field"]]).resolve()
			try:
				answer = judge.predict(
					{
						"type": "predict",
						"task": role["task"],
						"task_version": judge_task.version,
						"item_id": rec["id"],
						"input": {role["as"]: str(path)},
						"input_schema": judge_task.spec["input_schema"],
						"output_schema": judge_task.spec["output_schema"],
						"output_dir": str((out / "judges" / S._safe(rec["id"])).resolve()),
					}
				)
			except Exception as exc:  # a judge that fails leaves this item unjudged, not the run
				answer = {
					"error": str(exc) if isinstance(exc, A.AdapterError) else f"{type(exc).__name__}: {exc}"
				}
			rec.setdefault("judges", {})[name] = (
				answer.get("output") if "output" in answer else {"error": str(answer.get("error"))}
			)
		A.close_adapter(judge)
	return info


def _judge_failed(info: dict, name: str, spec: str, role: dict, pending: list[dict], exc: Exception) -> None:
	error = str(exc) if isinstance(exc, A.AdapterError) else f"{type(exc).__name__}: {exc}"
	info[name] = {
		"spec": spec,
		"name": "failed to start",
		"revision": "",
		"task": role["task"],
		"error": error,
	}
	for rec in pending:
		rec.setdefault("judges", {})[name] = {"error": f"judge failed to start: {error}"[:500]}


def _outputs(task: T.Task, items: list[T.Item], records: dict, ctx: S.Ctx) -> tuple[list, dict]:
	outputs = []
	counts = {"refused": 0, "malformed": 0, "error": 0, "judge": 0}
	failed = []
	for item in items:
		rec = records.get(item.id) or {"status": "error", "error": "no prediction"}
		if rec.get("judges"):
			ctx.judges[item.id] = rec["judges"]
			if any(isinstance(v, dict) and "error" in v for v in rec["judges"].values()):
				counts["judge"] += 1
		if rec["status"] == "ok":
			pred, _reason = S.check_prediction(task, rec["output"], item, ctx)
			if pred is None:
				counts["malformed"] += 1
				failed.append(item.id)
			outputs.append(pred)
		else:
			counts[rec["status"] if rec["status"] in counts else "error"] += 1
			failed.append(item.id)
			outputs.append(None)
	return outputs, {"count": len(failed), **counts, "items": failed}


def baseline_outputs(task: T.Task, items: list[T.Item], root: Path, ctx: S.Ctx) -> tuple[list, int]:
	dev = D.load_items(root, "dev")
	bctx = S.Ctx(task=task, root=root, run_dir=ctx.run_dir, split=ctx.split, dev_items=dev)
	predict = task.baseline.make(dev, bctx)
	outputs = []
	failures = 0
	input_paths = jsonschema.path_fields(task.spec["input_schema"])
	for item in items:
		out_dir = bctx.out_dir(item.id, "baseline")
		try:
			if task.kind == "episodic":
				env = task.scorer.make_env(item)
				actions = []
				max_steps = int(task.spec.get("max_steps") or 500)
				while not env.done and len(actions) < max_steps:
					action = predict(item, env.observe())
					env.step(action)
					actions.append(action)
				raw = {"actions": actions}
			else:
				resolved = T.Item(
					item.id, item.split, item.group, D.resolve_input(item.input, root, input_paths), None, {}
				)
				raw = predict(resolved, out_dir)
				raw = _normalise_output(task, raw, out_dir, ctx.run_dir)
		except S.Malformed:
			raw = None
		pred, _reason = (None, "failed") if raw is None else S.check_prediction(task, raw, item, ctx)
		if pred is None:
			failures += 1
		outputs.append(pred)
	return outputs, failures


def _score_block(task: T.Task, scored: dict) -> tuple[dict, list[dict]]:
	names = [task.primary, *task.secondary]
	blocks = [{"metric": n, **scored["metrics"][n]} for n in names]
	return blocks[0], blocks[1:]


def score_run(run_dir: Path, ratings_files: list[Path] | None = None) -> dict:
	run_dir = Path(run_dir)
	run = json.loads((run_dir / "run.json").read_text())
	task = T.load(run["task"])
	root = D.root_for_run(task, run)
	items = D.load_items(root, run["split"])
	if run.get("limit"):
		items = items[: run["limit"]]
	records = {
		r["id"]: r
		for r in (
			json.loads(line)
			for line in (run_dir / "predictions.jsonl").read_text(encoding="utf-8").splitlines()
			if line.strip()
		)
	}
	dev = D.load_items(root, "dev")
	ctx = S.Ctx(task=task, root=root, run_dir=run_dir, split=run["split"], dev_items=dev)
	outputs, failures = _outputs(task, items, records, ctx)
	ratings = b_ratings = None
	if ratings_files:
		from foames_ai_tasks import ratings as RT

		loaded = RT.load_ratings(task, run_dir, ratings_files)
		ratings = {k: v for k, v in loaded.items() if not k.startswith(RT.BASELINE_PREFIX)}
		b_ratings = {
			k[len(RT.BASELINE_PREFIX) :]: v for k, v in loaded.items() if k.startswith(RT.BASELINE_PREFIX)
		}
	scored = S.score(task, items, outputs, ctx, ratings=ratings)
	primary, secondary = _score_block(task, scored)
	bctx = S.Ctx(task=task, root=root, run_dir=run_dir, split=run["split"], dev_items=dev)
	b_outputs, b_fail = baseline_outputs(task, items, root, bctx)
	b_path = run_dir / "baseline-predictions.jsonl"
	b_records = [
		{
			"id": it.id,
			"input": _view(it.input),
			"status": "ok" if o is not None else "malformed",
			# scorer scratch keys stay out
			"output": {k: v for k, v in o.items() if not k.startswith("_")} if isinstance(o, dict) else o,
		}
		for it, o in zip(items, b_outputs, strict=False)
	]
	b_judges: dict = {}
	if task.spec.get("judges"):
		# The baseline's outputs go to the same judges as the model's, so both are scored alike.
		# Judge answers saved by an earlier scoring are reused while the baseline output is the
		# same, so rescoring gives the same baseline without calling the judges again.
		saved = {r["id"]: r for r in D._read_jsonl(b_path)}
		for rec in b_records:
			old = saved.get(rec["id"])
			kept = {
				role: answer
				for role, answer in ((old or {}).get("judges") or {}).items()
				if not (isinstance(answer, dict) and "error" in answer)  # failed answers are retried
			}
			if old and old.get("output") == rec["output"] and kept:
				rec["judges"] = kept
		chosen = {role: j["spec"] for role, j in (run.get("judges") or {}).items()}
		b_judges = _run_judges(task, b_records, run_dir, chosen, float(task.spec.get("timeout_s") or 600))
		bctx.judges = {r["id"]: r["judges"] for r in b_records if r.get("judges")}
	with b_path.open("w", encoding="utf-8", newline="\n") as fh:
		for row in b_records:
			fh.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")
	b_scored = S.score(task, items, b_outputs, bctx, ratings=b_ratings)
	b_primary, b_secondary = _score_block(task, b_scored)
	lat = sorted(run.get("latencies_ms") or [])
	expected = D.expected_hash(task, run.get("voice") or D.DEFAULT_VOICE)
	sha = run["dataset"]["sha256"]
	reasons = []
	if A.is_mock(run["adapter"]["spec"]):
		reasons.append("mock adapter: the suite's own test double, not a model")
	# A real synthetic voice makes audio the manifest cannot know in advance. Such a run records
	# its own dataset hash and generator hash, and anyone with the same voice can reproduce it.
	hash_match = None if expected is None and D.uses_voice(task) else expected == sha
	if hash_match is False:
		reasons.append("dataset hash differs from the manifest")
	if D.uses_voice(task) and not V.is_publishable(run.get("voice")):
		reasons.append("surrogate voice: speech tasks need a real synthetic voice (--voice cmd:...)")
	if not run["model"]["revision"]:
		reasons.append("the adapter did not report an exact model revision")
	if run.get("limit"):
		reasons.append("run on a subset of the split (--limit)")
	run_judges = run.get("judges") or {}
	for role in [r["role"] for r in task.spec.get("judges") or []] + list(run_judges):
		spec = (run_judges.get(role) or {}).get("spec") or DEFAULT_JUDGES.get(role) or ""
		reason = f"{role} judge is the mock adapter"
		if A.is_mock(spec) and reason not in reasons:
			reasons.append(reason)
		failed = f"{role} judge failed to start"
		started = [(run_judges.get(role) or {}).get("error"), (b_judges.get(role) or {}).get("error")]
		if any(started) and failed not in reasons:
			reasons.append(failed)
	measured = [b for b in [primary, *secondary] if b["source"] != "not_measured"]
	if not measured:
		reasons.append("no metric was measured")
	result = {
		"format": R.RESULT_FORMAT,
		"task": {
			"id": task.id,
			"version": task.version,
			"family": task.spec["family"],
			"kind": task.kind,
			"scoring": task.scoring,
		},
		"dataset": {
			"id": task.manifest["id"],
			"version": str(task.manifest["version"]),
			"sha256": sha,
			"manifest_sha256_match": hash_match,
			"generator_sha256": run["dataset"].get("generator_sha256"),
			"split": run["split"],
			"items": len(items),
			"voice": run.get("voice"),
			"license": task.manifest["license"]["spdx"],
			"source": task.manifest.get("source") or {},
		},
		"model": run["model"],
		"adapter": run["adapter"],
		"judges": run.get("judges") or {},
		"settings": run["settings"],
		"seed": run["seed"],
		"hardware": run["hardware"],
		"scores": {"primary": primary, "secondary": secondary},
		"extra": scored["extra"],
		"baseline": {
			"name": task.baseline.NAME,
			"primary": b_primary,
			"secondary": b_secondary,
			"failures": b_fail,
		},
		"latency_ms": {
			"median": round(M.percentile(lat, 0.5), 3) if lat else None,
			"p95": round(M.percentile(lat, 0.95), 3) if lat else None,
			"calls": len(lat),
		},
		"peak_memory_mb": run["peak_memory_mb"],
		"cost_usd": run["cost_usd"],
		"failures": failures,
		"date": run["date"],
		"publishable": not reasons,
		"unpublishable_reasons": reasons,
		"notice": T.NOTICE,
	}
	R.write_result(run_dir / "result.json", result)
	return result
