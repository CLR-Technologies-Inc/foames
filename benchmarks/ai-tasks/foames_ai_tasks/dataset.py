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

"""Generating, hashing, loading and checking task datasets.

Every dataset in the suite is produced by its task's ``generate.py`` from a fixed seed, so the
repository holds code, not data. ``materialize`` writes a dataset into the data folder:

    <data>/<task id>/<dataset version>/<voice>/
        inputs/dev.jsonl  inputs/test.jsonl         id, group and input of each item
        references/dev.jsonl  references/test.jsonl id and reference answer of each item
        meta/dev.jsonl  meta/test.jsonl             id and leakage metadata (time, group detail)
        media/...                                   images, audio, frames, point clouds
        dataset.json                                id, version, sha256, counts, voice

The dataset hash is the SHA-256 of the sorted lines ``<relative path>\\t<file sha256>`` for
every file except dataset.json. A dataset whose hash differs from its manifest is not used for
published results.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

from foames_ai_tasks import media
from foames_ai_tasks.paths import data_dir
from foames_ai_tasks.task import Item, Task

DEFAULT_VOICE = "surrogate"


class DatasetError(ValueError):
	"""A dataset could not be generated or does not match its manifest."""


class GenContext:
	"""Handed to ``generate(seed, ctx)``: writes media files under the dataset root."""

	def __init__(self, root: Path, voice=None):
		self.root = root
		self.voice = voice

	def path(self, rel: str) -> Path:
		p = self.root / rel
		p.parent.mkdir(parents=True, exist_ok=True)
		return p

	def png(self, rel: str, image: media.Image) -> str:
		media.write_png(self.path(rel), image)
		return rel

	def wav(self, rel: str, samples: list[float], rate: int) -> str:
		media.write_wav(self.path(rel), samples, rate)
		return rel

	def frames(self, rel: str, frames: list[media.Image], fps: float) -> str:
		media.write_frames(self.path(rel), frames, fps)
		return rel

	def points(self, rel: str, pts) -> str:
		media.write_points(self.path(rel), pts)
		return rel

	def text(self, rel: str, content: str) -> str:
		self.path(rel).write_text(content, encoding="utf-8", newline="\n")
		return rel

	def speak(self, text: str, rate: int) -> list[float]:
		"""Speech samples for ``text`` from the selected voice (see voice.py)."""
		from foames_ai_tasks import voice as voices

		return voices.render(self.voice or DEFAULT_VOICE, text, rate)


def file_digest(path: Path) -> str:
	"""SHA-256 of a dataset file. A PNG is hashed by its decoded pixels and size, so the hash
	is the same whichever zlib build compressed it (builds differ in their output bytes)."""
	blob = path.read_bytes()
	if path.suffix.lower() == ".png":
		img = media.decode_png(blob)
		blob = b"png\0%d\0%d\0%d\0" % (img.width, img.height, img.channels) + bytes(img.data)
	return hashlib.sha256(blob).hexdigest()


def tree_hash(root: Path) -> str:
	"""Hash of a generated dataset: every file's relative path and digest, in path order."""
	lines = []
	for p in sorted(root.rglob("*")):
		if p.is_file() and p.name != "dataset.json":
			rel = p.relative_to(root).as_posix()
			lines.append(f"{rel}\t{file_digest(p)}\n")
	return hashlib.sha256("".join(lines).encode()).hexdigest()


_GENERATOR_MODULES = (
	"synth.py",
	"corpora.py",
	"shiftlog.py",
	"draw.py",
	"scenes.py",
	"audio.py",
	"solids.py",
	"genkit.py",
	"media.py",
	"voice.py",
	"dataset.py",
)


def generator_fingerprint(task: Task) -> str:
	"""Hash of the code a dataset is generated from; a change regenerates the cached copy."""
	h = hashlib.sha256()
	pkg = Path(__file__).resolve().parent
	local = sorted(p for p in task.folder.glob("*.py"))  # generate.py and any helper it loads
	for p in [*local, *(pkg / n for n in _GENERATOR_MODULES)]:
		# A Windows checkout may turn LF into CRLF; the code is the same.
		h.update(p.name.encode() + b"\0" + p.read_bytes().replace(b"\r\n", b"\n"))
	return h.hexdigest()


def expected_hash(task: Task, voice: str) -> str | None:
	sha = task.manifest.get("sha256")
	if isinstance(sha, dict):
		return sha.get(voice)
	return sha if voice == DEFAULT_VOICE else None


def uses_voice(task: Task) -> bool:
	return isinstance(task.manifest.get("sha256"), dict)


def _dump_jsonl(path: Path, rows: list[dict]) -> None:
	path.parent.mkdir(parents=True, exist_ok=True)
	with path.open("w", encoding="utf-8", newline="\n") as fh:
		for row in rows:
			fh.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")


def _read_jsonl(path: Path) -> list[dict]:
	if not path.is_file():
		return []
	return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def dataset_root(task: Task, voice: str = DEFAULT_VOICE) -> Path:
	voice_key = voice if uses_voice(task) else DEFAULT_VOICE
	return data_dir() / task.id / str(task.manifest["version"]) / _safe(voice_key)


def _safe(name: str) -> str:
	"""Folder name for a voice. Other voices than the surrogate carry a hash of the full voice
	spec, so two commands that read alike after cleaning never share a cache folder."""
	clean = "".join(c if c.isalnum() or c in "-_." else "_" for c in name)
	if name == DEFAULT_VOICE:
		return clean
	return f"{clean[:40] or 'voice'}-{hashlib.sha256(name.encode()).hexdigest()[:12]}"


def generate_into(task: Task, root: Path, voice: str = DEFAULT_VOICE) -> dict:
	"""Run the task's generator into ``root`` (which must be empty) and write dataset.json."""
	ctx = GenContext(root, voice=voice if uses_voice(task) else None)
	rows = task.generator.generate(int(task.manifest["seed"]), ctx)
	if not rows:
		raise DatasetError(f"{task.id}: the generator produced no items")
	seen = set()
	by_split: dict[str, dict[str, list[dict]]] = {}
	for row in rows:
		for key in ("id", "split", "group", "input", "reference"):
			if key not in row:
				raise DatasetError(f"{task.id}: generated item lacks {key!r}")
		if row["id"] in seen:
			raise DatasetError(f"{task.id}: duplicate item id {row['id']!r}")
		seen.add(row["id"])
		if row["split"] not in ("dev", "test"):
			raise DatasetError(f"{task.id}: item {row['id']} has split {row['split']!r}")
		parts = by_split.setdefault(row["split"], {"inputs": [], "references": [], "meta": []})
		parts["inputs"].append({"id": row["id"], "group": row["group"], "input": row["input"]})
		parts["references"].append({"id": row["id"], "reference": row["reference"]})
		parts["meta"].append({"id": row["id"], "group": row["group"], **(row.get("meta") or {})})
	for split, parts in by_split.items():
		for kind, rows_ in parts.items():
			_dump_jsonl(root / kind / f"{split}.jsonl", rows_)
	sha = tree_hash(root)
	info = {
		"task": task.id,
		"dataset": task.manifest["id"],
		"version": str(task.manifest["version"]),
		"voice": voice if uses_voice(task) else None,
		"sha256": sha,
		"items": {s: len(p["inputs"]) for s, p in sorted(by_split.items())},
		"generator_sha256": generator_fingerprint(task),
	}
	(root / "dataset.json").write_text(
		json.dumps(info, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
	)
	return info


def root_for_run(task: Task, run: dict) -> Path:
	"""The dataset a run used, found from its task and voice (so a run folder can move between
	machines). Raises when the dataset no longer matches the hash the run recorded."""
	voice = run.get("voice") or DEFAULT_VOICE
	recorded = (run.get("dataset") or {}).get("sha256")
	root = dataset_root(task, voice)
	info_path = root / "dataset.json"
	if recorded and info_path.is_file():
		# The cached copy the run used is kept as it is, even when the generator code has changed
		# since, so rescoring never regenerates or replaces it.
		info = json.loads(info_path.read_text(encoding="utf-8"))
		if info.get("sha256") == recorded and tree_hash(root) == recorded:
			return root
	root, info = materialize(task, voice=voice)
	if recorded and info.get("sha256") != recorded:
		raise RuntimeError(
			f"{task.id}: the dataset has changed since this run (hash {recorded[:12]} -> {info.get('sha256', '')[:12]})"
		)
	return root


def materialize(task: Task, voice: str = DEFAULT_VOICE, force: bool = False) -> tuple[Path, dict]:
	"""Generate the dataset if needed and return (root, dataset.json contents)."""
	root = dataset_root(task, voice)
	info_path = root / "dataset.json"
	if info_path.is_file() and not force:
		info = json.loads(info_path.read_text(encoding="utf-8"))
		want_voice = voice if uses_voice(task) else None
		if (
			info.get("voice") == want_voice
			and info.get("sha256") == tree_hash(root)
			and info.get("generator_sha256") == generator_fingerprint(task)
		):
			return root, info
	tmp = Path(tempfile.mkdtemp(prefix=f".{task.id}-", dir=_ensure(root.parent)))
	try:
		info = generate_into(task, tmp, voice)
		if root.exists():
			shutil.rmtree(root)
		tmp.rename(root)
	finally:
		if tmp.exists():
			shutil.rmtree(tmp, ignore_errors=True)
	return root, info


def _ensure(p: Path) -> Path:
	p.mkdir(parents=True, exist_ok=True)
	return p


def load_items(root: Path, split: str) -> list[Item]:
	inputs = _read_jsonl(root / "inputs" / f"{split}.jsonl")
	refs = {r["id"]: r["reference"] for r in _read_jsonl(root / "references" / f"{split}.jsonl")}
	meta = {m["id"]: m for m in _read_jsonl(root / "meta" / f"{split}.jsonl")}
	return [
		Item(
			id=row["id"],
			split=split,
			group=row["group"],
			input=row["input"],
			reference=refs.get(row["id"]),
			meta=meta.get(row["id"], {}),
		)
		for row in inputs
	]


def leakage_problems(task: Task, root: Path) -> list[str]:
	"""Checks that the dev and test splits cannot leak into each other."""
	problems = []
	dev = load_items(root, "dev")
	test = load_items(root, "test")
	if not test:
		problems.append(f"{task.id}: no test items")
	rule = task.manifest.get("split_rule")
	if rule == "group":
		shared = {i.group for i in dev} & {i.group for i in test}
		if shared:
			problems.append(f"{task.id}: groups in both splits: {sorted(shared)[:5]}")
	if rule == "time":
		dev_t = [i.meta.get("time_end", i.meta.get("time")) for i in dev]
		test_t = [i.meta.get("time") for i in test]
		if None in dev_t or None in test_t:
			problems.append(f"{task.id}: split_rule time needs meta.time on every item")
		elif dev_t and test_t and max(dev_t) >= min(test_t):
			problems.append(f"{task.id}: a dev item is not earlier than every test item")
	dev_inputs = {json.dumps(i.input, sort_keys=True) for i in dev}
	dup = [i.id for i in test if json.dumps(i.input, sort_keys=True) in dev_inputs]
	if dup:
		problems.append(f"{task.id}: test items whose input also appears in dev: {dup[:5]}")
	declared = task.manifest.get("splits") or {}
	for split, items in (("dev", dev), ("test", test)):
		want = (declared.get(split) or {}).get("items")
		if want is not None and want != len(items):
			problems.append(f"{task.id}: manifest says {want} {split} items, generator made {len(items)}")
	return problems


def resolve_input(value: Any, root: Path, locations: list[tuple]) -> Any:
	"""Turn the dataset-relative media paths in an input into absolute paths."""
	from foames_ai_tasks.schema import map_paths

	return map_paths(value, locations, lambda rel: str((root / rel).resolve()))
