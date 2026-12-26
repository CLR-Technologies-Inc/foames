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

"""Dev mean boxes: one box per class at that class's mean dev position and size, scored by how
often the class appears in a dev image."""

NAME = "dev-mean-boxes"


def make(dev_items, ctx):
	boxes = {}
	for it in dev_items:
		for o in it.reference["objects"]:
			boxes.setdefault(o["label"], []).append(o["box"])
	dets = []
	for label, bs in sorted(boxes.items()):
		mean_box = [sum(b[i] for b in bs) / len(bs) for i in range(4)]
		dets.append({"label": label, "box": mean_box, "score": len(bs) / len(dev_items)})
	return lambda item, out_dir: {"detections": [d for d in dets if d["label"] in item.input["labels"]]}
