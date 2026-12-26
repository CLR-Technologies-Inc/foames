"""Suite validation with the mock adapter: ``foames-ai-tasks validate``.

For every task it checks that

1. the folder is complete: task.yaml fields, schemas, manifest, scorer, baseline, generator,
   README sections and the fitness notice (task.check_task);
2. the generator reproduces the dataset whose hash the manifest records;
3. dev and test cannot leak into each other (groups, time order, duplicate inputs);
4. the task folder and the dataset pass the secret and personal-data scan;
5. the scorer's examples give their known scores for correct and incorrect predictions and
   reject the malformed ones;
6. the mock adapter's oracle reaches the scorer's expected best score, the baseline runs, and
   malformed, refused and erroring answers are all counted as failures, none dropped;
7. scoring the same predictions twice gives the same scores;
8. every result written matches the result format; rated tasks also go through a blinded
   packet with two fixture raters.
"""

from __future__ import annotations

import csv
import json
import math
import shutil
import tempfile
import time
from pathlib import Path

from foames_ai_tasks import dataset as D
from foames_ai_tasks import runner
from foames_ai_tasks import scan as SC
from foames_ai_tasks import scoring as S
from foames_ai_tasks import task as T


def _close(a, b, tol=1e-6) -> bool:
    if a is None or b is None:
        return a is b
    return math.isclose(a, b, rel_tol=tol, abs_tol=tol)


def check_examples(task: T.Task, workdir: Path) -> list[str]:
    problems = []
    root, _ = D.materialize(task)
    ctx = S.Ctx(task=task, root=root, run_dir=workdir, dev_items=D.load_items(root, "dev"))
    cases = task.scorer.examples(ctx)
    kinds = {c["kind"] for c in cases}
    for need in ("correct", "incorrect", "malformed"):
        if need not in kinds:
            problems.append(f"{task.id}: scorer examples lack a {need!r} case")
    for case in cases:
        items = case["items"]
        preds = []
        rejected = 0
        for item, out in zip(items, case["outputs"]):
            pred, reason = S.check_prediction(task, out, item, ctx)
            rejected += pred is None
            preds.append(pred)
        if case["kind"] == "malformed" and rejected < case.get("expect_rejected", 1):
            problems.append(f"{task.id}: example {case['name']!r}: malformed prediction was accepted")
        if case["kind"] != "malformed" and rejected:
            problems.append(f"{task.id}: example {case['name']!r}: {rejected} valid prediction(s) rejected")
        stats = S.item_stats(task, preds, items, ctx)
        got = task.scorer.aggregate(stats, items, ctx)
        for metric, want in (case.get("expect") or {}).items():
            if not _close(got.get(metric), want, case.get("tol", 1e-6)):
                problems.append(f"{task.id}: example {case['name']!r}: {metric} = {got.get(metric)!r}, expected {want!r}")
    return problems


def _oracle_ok(task: T.Task, value, result: dict | None = None) -> bool:
    """Check the oracle's score: the primary by default, or the metric ORACLE names (for
    tasks such as reinforcement learning, whose best achievable return varies by item)."""
    expect = getattr(task.scorer, "ORACLE", {"min": 1.0})
    if "metric" in expect and result is not None:
        blocks = [result["scores"]["primary"], *result["scores"]["secondary"]]
        value = next((b["value"] for b in blocks if b["metric"] == expect["metric"]), None)
    if value is None:
        return False
    if "min" in expect and value < expect["min"] - 1e-9:
        return False
    if "max" in expect and value > expect["max"] + 1e-9:
        return False
    return True


def _fixture_ratings(task: T.Task, run: Path, packet: Path) -> list[Path]:
    from foames_ai_tasks import ratings as RT

    RT.make_packet(task, [run], packet, seed=7)
    rubric = RT.load_rubric(task)
    crits = [c["id"] for c in rubric["criteria"]]
    hi = rubric["scale"]["max"]
    files = []
    with (packet / "ratings-template.csv").open() as fh:
        rows = list(csv.DictReader(fh))
    for r, offset in (("fixture-rater-1", 0), ("fixture-rater-2", 1)):
        path = packet / f"{r}.csv"
        with path.open("w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["blind_id", "rater_id", "rater_type", *crits, "comment"])
            for k, row in enumerate(rows):
                w.writerow([row["blind_id"], r, "human", *[hi - ((k + offset + j) % 2) for j in range(len(crits))], ""])
        files.append(path)
    return files


def validate_task(task_id: str, workdir: Path) -> dict:
    started = time.perf_counter()
    problems: list[str] = []
    try:
        task = T.load(task_id)
    except Exception as exc:  # report, do not crash the suite
        return {"task": task_id, "ok": False, "problems": [f"{task_id}: cannot load: {type(exc).__name__}: {exc}"]}
    problems += T.check_task(task)
    if problems:
        return {"task": task_id, "ok": False, "problems": problems}
    root, info = D.materialize(task, force=True)  # regenerate: the generator must reproduce the hash
    want = D.expected_hash(task, D.DEFAULT_VOICE)
    if want != info["sha256"]:
        problems.append(f"{task_id}: dataset hash {info['sha256']} differs from the manifest ({want})")
    problems += D.leakage_problems(task, root)
    findings = SC.scan_tree(task.folder, task.folder.parent) + SC.scan_tree(root, root.parent)
    problems += [f"{task_id}: scan: {f.kind} in {f.path}:{f.line}: {f.text!r}" for f in findings]
    problems += check_examples(task, workdir / "examples")
    n_test = len(D.load_items(root, task.spec["split"]))
    summary = {}
    for mode in ("oracle", "baseline", "malformed", "refuse", "error"):
        out = workdir / f"run-{mode}"
        try:
            result = runner.run_task(task_id, f"mock:{mode}", out)
        except Exception as exc:
            problems.append(f"{task_id}: mock:{mode} run crashed: {type(exc).__name__}: {exc}")
            continue
        prim = result["scores"]["primary"]
        summary[mode] = {"primary": prim["value"], "source": prim["source"], "failures": result["failures"]["count"]}
        if result["publishable"]:
            problems.append(f"{task_id}: a mock run was marked publishable")
        if mode == "oracle":
            if result["failures"]["count"]:
                problems.append(f"{task_id}: oracle predictions failed: {result['failures']['items'][:3]}")
            if task.scoring == "automatic" and not _oracle_ok(task, prim["value"], result):
                problems.append(f"{task_id}: oracle score misses {getattr(task.scorer, 'ORACLE', {'min': 1.0})}")
            again = runner.score_run(out)
            if json.dumps(again["scores"], sort_keys=True) != json.dumps(result["scores"], sort_keys=True) or json.dumps(
                again["baseline"], sort_keys=True
            ) != json.dumps(result["baseline"], sort_keys=True):
                problems.append(f"{task_id}: scoring the same predictions twice gave different scores")
            if task.scoring == "rated":
                files = _fixture_ratings(task, out, workdir / "packet")
                rated = runner.score_run(out, files)
                rp = rated["scores"]["primary"]
                if rp["source"] != "human" or rp["value"] is None:
                    problems.append(f"{task_id}: fixture ratings did not give a human-rated primary score")
                if rated["baseline"]["primary"]["value"] is None:
                    problems.append(f"{task_id}: fixture ratings did not score the baseline")
                if rated["extra"].get("rater_agreement_alpha") is None:
                    problems.append(f"{task_id}: no rater agreement was reported")
                summary["rated-fixture"] = {"primary": rp["value"], "alpha": rated["extra"].get("rater_agreement_alpha")}
        elif mode == "baseline":
            if result["failures"]["count"]:
                problems.append(f"{task_id}: the baseline produced invalid predictions: {result['failures']['items'][:3]}")
            if result["baseline"]["failures"]:
                problems.append(f"{task_id}: the in-process baseline produced invalid predictions")
        else:
            if result["failures"]["count"] != n_test:
                problems.append(f"{task_id}: mock:{mode} gave {result['failures']['count']} failures for {n_test} items")
            key = {"malformed": "malformed", "refuse": "refused", "error": "error"}[mode]
            if result["failures"][key] != n_test:
                problems.append(f"{task_id}: mock:{mode} was not counted as {key}")
    return {
        "task": task_id,
        "ok": not problems,
        "problems": problems,
        "dataset_sha256": info["sha256"],
        "items": info["items"],
        "mock": summary,
        "seconds": round(time.perf_counter() - started, 2),
    }


def validate_suite(task_ids: list[str] | None = None, keep: Path | None = None) -> list[dict]:
    ids = task_ids or T.list_ids()
    reports = []
    base = Path(tempfile.mkdtemp(prefix="fat-validate-")) if keep is None else keep
    try:
        for tid in ids:
            work = base / tid
            if work.exists():
                shutil.rmtree(work)
            work.mkdir(parents=True)
            reports.append(validate_task(tid, work))
    finally:
        if keep is None:
            shutil.rmtree(base, ignore_errors=True)
    return reports
