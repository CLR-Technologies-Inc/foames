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

"""Small helpers shared by the task scorers, baselines and generators."""

from __future__ import annotations

from collections import Counter
from typing import Any

from foames_ai_tasks import metrics as M
from foames_ai_tasks.task import Item

EXAMPLE_KINDS = ("correct", "incorrect", "malformed")


def item(id: str, input: dict, reference: Any, group: str = "g", split: str = "test", **meta) -> Item:
	return Item(id=id, split=split, group=group, input=input, reference=reference, meta=meta)


def example(
	name: str, kind: str, items: list[Item], outputs: list, expect: dict | None = None, **extra
) -> dict:
	if kind not in EXAMPLE_KINDS:
		raise ValueError(f"example {name!r}: kind must be one of {', '.join(EXAMPLE_KINDS)}, not {kind!r}")
	return {"name": name, "kind": kind, "items": items, "outputs": outputs, "expect": expect or {}, **extra}


def most_common(values: list) -> Any:
	"""The most frequent value; ties go to the value that sorts first, so the choice is fixed."""
	counts = Counter(values)
	best = max(counts.values())
	return sorted((v for v, c in counts.items() if c == best), key=str)[0]


def label_metrics(stats: list[dict], labels: list | None = None) -> dict:
	preds = [s["pred"] for s in stats]
	refs = [s["ref"] for s in stats]
	return {"macro_f1": M.macro_f1(preds, refs, labels), "accuracy": M.accuracy(preds, refs)}


def mean(values: list[float]) -> float:
	return sum(values) / len(values) if values else 0.0


def items_from(rows: list[dict], split: str) -> list[Item]:
	return [Item(r["id"], split, r["group"], r["input"], r["reference"], r.get("meta") or {}) for r in rows]


def check_detections(pred: dict, labels: list[str], limit: int = 100) -> dict:
	"""Shared check for object detection outputs: known labels, finite boxes, at most ``limit``."""
	import math

	from foames_ai_tasks.scoring import Malformed

	dets = pred["detections"]
	if len(dets) > limit:
		raise Malformed(f"{len(dets)} detections; at most {limit} are allowed per image")
	for d in dets:
		if d["label"] not in labels:
			raise Malformed(f"label {d['label']!r} is not one of {labels}")
		box = d["box"]
		if len(box) != 4 or not all(math.isfinite(v) for v in box) or box[2] < 0 or box[3] < 0:
			raise Malformed(f"box {box!r} is not [x, y, width, height] with width, height >= 0")
		if not math.isfinite(d["score"]):
			raise Malformed("score is not finite")
	return pred


def detection_metrics(stats: list[dict]) -> dict:
	"""mAP@[.50:.95] and AP@.50 from per-image :func:`metrics.coco_image_stats` results."""
	full = M.coco_map_from_stats(stats)
	at50 = M.coco_map_from_stats([{"n_truth": s["n_truth"], "rows": s["rows"][:1]} for s in stats])
	return {"map_50_95": full, "ap_50": at50}


DETECTION_OUTPUT = {
	"type": "object",
	"required": ["detections"],
	"properties": {
		"detections": {
			"type": "array",
			"items": {
				"type": "object",
				"required": ["label", "box", "score"],
				"properties": {
					"label": {"type": "string"},
					"box": {"type": "array", "items": {"type": "number"}},
					"score": {"type": "number"},
				},
			},
		}
	},
}


def read_mask(path, width: int | None = None, height: int | None = None) -> list[int]:
	"""A mask PNG as 0/1 values (any non-zero sample is 1); checks the size when given."""
	from foames_ai_tasks import media
	from foames_ai_tasks.scoring import Malformed

	try:
		img = media.read_png(path)
	except (media.MediaError, OSError) as exc:
		raise Malformed(f"mask is not a readable PNG: {exc}") from None
	if width is not None and (img.width, img.height) != (width, height):
		raise Malformed(f"mask is {img.width} x {img.height}; the image is {width} x {height}")
	g = img.gray()
	return [1 if v > 0 else 0 for v in g]


def write_mask(path, bits: list[int], width: int, height: int) -> str:
	from foames_ai_tasks import media

	img = media.Image(width, height, 1, bytearray(255 if b else 0 for b in bits))
	media.write_png(path, img)
	return str(path)


def iou_counts(pred: list[int] | None, ref: list[int]) -> dict:
	"""Intersection and union counts for class 0 (background) and class 1 (foreground)."""
	if pred is None:
		pred = [0] * len(ref)
	i1 = sum(1 for p, r in zip(pred, ref, strict=False) if p and r)
	u1 = sum(1 for p, r in zip(pred, ref, strict=False) if p or r)
	n = len(ref)
	i0 = n - u1
	u0 = n - i1
	return {"i0": i0, "u0": u0, "i1": i1, "u1": u1}


def read_gray(path, width: int | None = None, height: int | None = None) -> list[float]:
	"""A PNG as luma samples; raises Malformed when unreadable or of the wrong size."""
	from foames_ai_tasks import media
	from foames_ai_tasks.scoring import Malformed

	try:
		img = media.read_png(path)
	except (media.MediaError, OSError) as exc:
		raise Malformed(f"not a readable PNG: {exc}") from None
	if width is not None and (img.width, img.height) != (width, height):
		raise Malformed(f"image is {img.width} x {img.height}; expected {width} x {height}")
	return img.gray()
