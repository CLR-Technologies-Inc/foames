"""Loading a task folder: task.yaml, manifest.yaml, scorer.py, baseline.py, generate.py, README.md.

The scorer, baseline and generator modules are loaded by file path under a private module name,
so task folders need no package structure and never shadow each other.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

from foames_ai_tasks import schema as jsonschema
from foames_ai_tasks import yamlsub
from foames_ai_tasks.paths import TASKS_DIR

TASK_FIELDS = (
    "id",
    "version",
    "family",
    "description",
    "input_schema",
    "output_schema",
    "dataset",
    "split",
    "primary_metric",
    "secondary_metrics",
    "baseline",
    "license",
)
OPTIONAL_TASK_FIELDS = ("kind", "scoring", "judges", "notes", "max_steps", "timeout_s")
FAMILIES = (
    "text",
    "mixed-input",
    "vision-video-3d",
    "audio",
    "tables-forecasting",
    "robotics-learning",
    "graph",
)
KINDS = ("predict", "episodic")
SCORING = ("automatic", "rated")
MANIFEST_FIELDS = (
    "id",
    "version",
    "title",
    "source",
    "generator",
    "seed",
    "license",
    "sha256",
    "splits",
    "split_rule",
    "contains_personal_data",
    "contains_recorded_voice",
    "consent",
)
SPLIT_RULES = ("group", "time", "item")
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
README_SECTIONS = ("## Scenario", "## Data", "## Metric", "## Baseline", "## Changes from the issue", "## Limits")
NOTICE = (
    "A benchmark score does not establish fitness for safety, quality release or equipment control."
)


class TaskError(ValueError):
    """A task folder is incomplete or inconsistent."""


@dataclass
class Item:
    id: str
    split: str
    group: str
    input: dict
    reference: Any
    meta: dict = field(default_factory=dict)


@dataclass
class Task:
    folder: Path
    spec: dict
    manifest: dict
    scorer: ModuleType
    baseline: ModuleType
    generator: ModuleType

    @property
    def id(self) -> str:
        return self.spec["id"]

    @property
    def version(self) -> str:
        return self.spec["version"]

    @property
    def kind(self) -> str:
        return self.spec.get("kind", "predict")

    @property
    def scoring(self) -> str:
        return self.spec.get("scoring", "automatic")

    @property
    def primary(self) -> str:
        return self.spec["primary_metric"]

    @property
    def secondary(self) -> list[str]:
        return list(self.spec.get("secondary_metrics") or [])

    def metric_info(self, name: str) -> dict:
        info = getattr(self.scorer, "METRICS", {}).get(name)
        if info is None:
            raise TaskError(f"{self.id}: scorer does not describe metric {name!r}")
        return info

    def higher_is_better(self, name: str) -> bool:
        return bool(self.metric_info(name).get("higher_is_better", True))


def _load_module(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise TaskError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def task_dirs() -> list[Path]:
    return sorted(p for p in TASKS_DIR.iterdir() if p.is_dir() and (p / "task.yaml").is_file())


def list_ids() -> list[str]:
    return [p.name for p in task_dirs()]


_CACHE: dict[str, Task] = {}


def load(task_id: str) -> Task:
    if task_id in _CACHE:
        return _CACHE[task_id]
    folder = TASKS_DIR / task_id
    if not (folder / "task.yaml").is_file():
        raise TaskError(f"unknown task {task_id!r}; see `foames-ai-tasks list`")
    spec = yamlsub.load(folder / "task.yaml")
    manifest = yamlsub.load(folder / "manifest.yaml")
    safe = re.sub(r"\W", "_", task_id)
    missing = [n for n in ("scorer.py", "baseline.py", "generate.py") if not (folder / n).is_file()]
    if missing:
        raise TaskError(f"{task_id}: missing {', '.join(missing)}")
    task = Task(
        folder=folder,
        spec=spec,
        manifest=manifest,
        scorer=_load_module(folder / "scorer.py", f"_fat_{safe}_scorer"),
        baseline=_load_module(folder / "baseline.py", f"_fat_{safe}_baseline"),
        generator=_load_module(folder / "generate.py", f"_fat_{safe}_generate"),
    )
    _CACHE[task_id] = task
    return task


def check_task(task: Task) -> list[str]:
    """Structural problems with a task folder (empty when it is complete)."""
    errors: list[str] = []
    spec, man = task.spec, task.manifest
    where = task.folder.name
    if not isinstance(spec, dict):
        return [f"{where}: task.yaml is not a mapping"]
    for name in TASK_FIELDS:
        if name not in spec:
            errors.append(f"{where}: task.yaml lacks {name!r}")
    for name in spec:
        if name not in TASK_FIELDS + OPTIONAL_TASK_FIELDS:
            errors.append(f"{where}: task.yaml has unknown field {name!r}")
    if errors:
        return errors
    if spec["id"] != where:
        errors.append(f"{where}: id {spec['id']!r} differs from the folder name")
    if not SEMVER.match(str(spec["version"])):
        errors.append(f"{where}: version must be MAJOR.MINOR.PATCH")
    if spec["family"] not in FAMILIES:
        errors.append(f"{where}: family {spec['family']!r} not in {FAMILIES}")
    if spec.get("kind", "predict") not in KINDS:
        errors.append(f"{where}: kind must be one of {KINDS}")
    if spec.get("scoring", "automatic") not in SCORING:
        errors.append(f"{where}: scoring must be one of {SCORING}")
    if spec["split"] not in ("test", "dev"):
        errors.append(f"{where}: split must be test or dev")
    for key in ("input_schema", "output_schema"):
        errors += jsonschema.check_schema(spec[key], f"{where}.{key}")
    if spec["dataset"] != man.get("id"):
        errors.append(f"{where}: dataset {spec['dataset']!r} differs from manifest id {man.get('id')!r}")
    if not isinstance(spec["secondary_metrics"], list):
        errors.append(f"{where}: secondary_metrics must be a list")
    metrics = getattr(task.scorer, "METRICS", None)
    if not isinstance(metrics, dict):
        errors.append(f"{where}: scorer.py lacks METRICS")
    else:
        for name in [spec["primary_metric"], *spec["secondary_metrics"]]:
            if name not in metrics:
                errors.append(f"{where}: metric {name!r} is not in scorer.METRICS")
    for fn in ("item_stats", "aggregate", "oracle", "examples"):
        if not callable(getattr(task.scorer, fn, None)):
            errors.append(f"{where}: scorer.py lacks {fn}()")
    if task.kind == "episodic" and not callable(getattr(task.scorer, "make_env", None)):
        errors.append(f"{where}: an episodic task's scorer needs make_env()")
    if task.scoring == "rated":
        if not (task.folder / "rubric.yaml").is_file():
            errors.append(f"{where}: a rated task needs rubric.yaml")
    if not callable(getattr(task.baseline, "make", None)) or not isinstance(getattr(task.baseline, "NAME", None), str):
        errors.append(f"{where}: baseline.py needs NAME and make()")
    elif task.baseline.NAME != spec["baseline"]:
        errors.append(f"{where}: task.yaml baseline {spec['baseline']!r} differs from baseline.NAME")
    if not callable(getattr(task.generator, "generate", None)):
        errors.append(f"{where}: generate.py lacks generate()")
    # Manifest.
    if not isinstance(man, dict):
        return errors + [f"{where}: manifest.yaml is not a mapping"]
    for name in MANIFEST_FIELDS:
        if name not in man:
            errors.append(f"{where}: manifest.yaml lacks {name!r}")
    if man.get("split_rule") not in SPLIT_RULES:
        errors.append(f"{where}: manifest split_rule must be one of {SPLIT_RULES}")
    if not isinstance(man.get("license"), dict) or not man["license"].get("spdx"):
        errors.append(f"{where}: manifest license needs an spdx identifier")
    if not isinstance(man.get("source"), dict) or not man["source"].get("type"):
        errors.append(f"{where}: manifest source needs a type")
    if man.get("contains_personal_data") is not False:
        errors.append(f"{where}: manifest must state contains_personal_data: false")
    # README.
    readme = task.folder / "README.md"
    if not readme.is_file():
        errors.append(f"{where}: README.md is missing")
    else:
        text = readme.read_text(encoding="utf-8")
        for section in README_SECTIONS:
            if section not in text:
                errors.append(f"{where}: README.md lacks the section {section!r}")
        if NOTICE not in text:
            errors.append(f"{where}: README.md lacks the fitness notice")
    return errors
