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

    A path outside the item's output folder is left as it is; the scorer then rejects it as
    malformed, because a prediction may name only files the adapter wrote for this item.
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
            return path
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
        rec: dict[str, Any] = {"id": item.id, "input": _view(item.input), "status": "ok", "output": None, "error": None}
        resolved = D.resolve_input(item.input, root, input_paths)
        start = time.perf_counter()
        try:
            if task.kind == "episodic":
                rec.update(_run_episode(task, adapter, item, resolved, latencies))
                elapsed = None
            else:
                answer = adapter.predict(
                    {
                        "type": "predict",
                        "task": task.id,
                        "task_version": task.version,
                        "item_id": item.id,
                        "input": resolved,
                        "input_schema": task.spec["input_schema"],
                        "output_schema": task.spec["output_schema"],
                        "output_dir": str(out_dir.resolve()),
                    }
                )
                elapsed = (time.perf_counter() - start) * 1000
                latencies.append(elapsed)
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
                    rec["output"] = _normalise_output(task, answer["output"], out_dir, out)
                if answer.get("cost_usd") is not None:
                    rec["cost_usd"] = answer["cost_usd"]
        except A.AdapterError as exc:
            elapsed = (time.perf_counter() - start) * 1000
            rec["status"] = "error"
            rec["error"] = str(exc)[:500]
            if isinstance(adapter, A.SubprocessAdapter) and adapter.proc.poll() is not None:
                records.append({**rec, "latency_ms": elapsed})
                for rest in items[len(records) :]:
                    records.append({"id": rest.id, "input": _view(rest.input), "status": "error", "output": None, "error": "adapter process had exited", "latency_ms": None})
                break
        rec["latency_ms"] = elapsed
        records.append(rec)
    closing = adapter.close() or {}
    memory = _peak_memory(in_process, closing)
    if in_process:
        tracemalloc.stop()
    judge_info = _run_judges(task, records, out, judges or {}, timeout_s)
    with (out / "predictions.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for rec in records:
            fh.write(json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n")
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


def _peak_memory(in_process: bool, closing: dict) -> dict:
    if closing.get("peak_memory_mb") is not None:
        return {"value": float(closing["peak_memory_mb"]), "method": "reported by the adapter"}
    if in_process:
        _, peak = tracemalloc.get_traced_memory()
        return {"value": round(peak / 2**20, 2), "method": "Python allocations in process (tracemalloc)"}
    try:
        import resource

        rss = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        mb = rss / 2**20 if sys.platform == "darwin" else rss / 1024
        return {"value": round(mb, 2), "method": "peak resident set of child processes (getrusage)"}
    except (ImportError, OSError):
        return {"value": None, "method": "not available on this platform"}


def _run_episode(task: T.Task, adapter: A.Adapter, item: T.Item, resolved: dict, latencies: list) -> dict:
    env = task.scorer.make_env(item)
    action_schema = task.spec["output_schema"]["properties"]["actions"]["items"]
    max_steps = int(task.spec.get("max_steps") or 500)
    actions = []
    status, error = "ok", None
    while not env.done and len(actions) < max_steps:
        start = time.perf_counter()
        answer = adapter.act(
            {
                "type": "act",
                "task": task.id,
                "task_version": task.version,
                "item_id": item.id,
                "episode_step": len(actions),
                "config": resolved,
                "observation": env.observe(),
                "action_schema": action_schema,
            }
        )
        latencies.append((time.perf_counter() - start) * 1000)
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
        judge = A.open_adapter(spec, timeout_s=timeout_s)
        hello = judge.hello({"type": "hello", "protocol": A.PROTOCOL, "suite": __version__, "task": role["task"]})
        info[name] = {"spec": spec, "name": str(hello.get("name") or "unknown"), "revision": str(hello.get("revision") or ""), "task": role["task"]}
        for rec in records:
            if rec["status"] != "ok":
                continue
            value = rec["output"].get(role["field"])
            if not isinstance(value, str):
                continue
            path = (out / value).resolve()
            try:
                answer = judge.predict(
                    {
                        "type": "predict",
                        "task": role["task"],
                        "item_id": rec["id"],
                        "input": {role["as"]: str(path)},
                        "output_schema": T.load(role["task"]).spec["output_schema"],
                        "output_dir": str((out / "judges" / S._safe(rec["id"])).resolve()),
                    }
                )
            except A.AdapterError as exc:
                answer = {"error": str(exc)}
            rec.setdefault("judges", {})[name] = answer.get("output") if "output" in answer else {"error": str(answer.get("error"))}
        judge.close()
    return info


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
            pred, reason = S.check_prediction(task, rec["output"], item, ctx)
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
                resolved = T.Item(item.id, item.split, item.group, D.resolve_input(item.input, root, input_paths), None, {})
                raw = predict(resolved, out_dir)
                raw = _normalise_output(task, raw, out_dir, ctx.run_dir)
        except S.Malformed:
            raw = None
        pred, reason = (None, "failed") if raw is None else S.check_prediction(task, raw, item, ctx)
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
    root = Path(run["dataset_root"])
    items = D.load_items(root, run["split"])
    if run.get("limit"):
        items = items[: run["limit"]]
    records = {
        r["id"]: r
        for r in (json.loads(line) for line in (run_dir / "predictions.jsonl").read_text(encoding="utf-8").splitlines() if line.strip())
    }
    dev = D.load_items(root, "dev")
    ctx = S.Ctx(task=task, root=root, run_dir=run_dir, split=run["split"], dev_items=dev)
    outputs, failures = _outputs(task, items, records, ctx)
    ratings = b_ratings = None
    if ratings_files:
        from foames_ai_tasks import ratings as RT

        loaded = RT.load_ratings(task, run_dir, ratings_files)
        ratings = {k: v for k, v in loaded.items() if not k.startswith(RT.BASELINE_PREFIX)}
        b_ratings = {k[len(RT.BASELINE_PREFIX) :]: v for k, v in loaded.items() if k.startswith(RT.BASELINE_PREFIX)}
    scored = S.score(task, items, outputs, ctx, ratings=ratings)
    primary, secondary = _score_block(task, scored)
    bctx = S.Ctx(task=task, root=root, run_dir=run_dir, split=run["split"], dev_items=dev)
    b_outputs, b_fail = baseline_outputs(task, items, root, bctx)
    if task.spec.get("judges"):
        # The baseline's outputs go to the same judges as the model's, so both are scored alike.
        b_records = [{"id": it.id, "status": "ok" if o is not None else "malformed", "output": o} for it, o in zip(items, b_outputs)]
        chosen = {role: j["spec"] for role, j in (run.get("judges") or {}).items()}
        _run_judges(task, b_records, run_dir, chosen, float(task.spec.get("timeout_s") or 600))
        bctx.judges = {r["id"]: r["judges"] for r in b_records if r.get("judges")}
    with (run_dir / "baseline-predictions.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for item, b_out in zip(items, b_outputs):
            shown = {k: v for k, v in b_out.items() if not k.startswith("_")} if isinstance(b_out, dict) else b_out  # scorer scratch keys stay out
            row = {"id": item.id, "input": _view(item.input), "status": "ok" if b_out is not None else "malformed", "output": shown}
            fh.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")
    b_scored = S.score(task, items, b_outputs, bctx, ratings=b_ratings)
    b_primary, b_secondary = _score_block(task, b_scored)
    lat = sorted(run.get("latencies_ms") or [])
    expected = D.expected_hash(task, run.get("voice") or D.DEFAULT_VOICE)
    sha = run["dataset"]["sha256"]
    reasons = []
    if A.is_mock(run["adapter"]["spec"]):
        reasons.append("mock adapter: the suite's own test double, not a model")
    if expected != sha:
        reasons.append("dataset hash differs from the manifest")
    if D.uses_voice(task) and not V.is_publishable(run.get("voice")):
        reasons.append("surrogate voice: speech tasks need a real synthetic voice (--voice cmd:...)")
    if not run["model"]["revision"]:
        reasons.append("the adapter did not report an exact model revision")
    if run.get("limit"):
        reasons.append("run on a subset of the split (--limit)")
    for role, j in (run.get("judges") or {}).items():
        if A.is_mock(j["spec"]):
            reasons.append(f"{role} judge is the mock adapter")
    measured = [b for b in [primary, *secondary] if b["source"] != "not_measured"]
    if not measured:
        reasons.append("no metric was measured")
    result = {
        "format": R.RESULT_FORMAT,
        "task": {"id": task.id, "version": task.version, "family": task.spec["family"], "kind": task.kind, "scoring": task.scoring},
        "dataset": {
            "id": task.manifest["id"],
            "version": str(task.manifest["version"]),
            "sha256": sha,
            "manifest_sha256_match": expected == sha,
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
        "baseline": {"name": task.baseline.NAME, "primary": b_primary, "secondary": b_secondary, "failures": b_fail},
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
