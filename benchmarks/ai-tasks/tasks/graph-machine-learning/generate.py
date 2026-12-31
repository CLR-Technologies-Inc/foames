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

"""Part / operation / machine / material graphs of two plants, with held-out links to predict."""

from foames_ai_tasks.synth import Rng

FAMILIES = {
	"bracket": {
		"material": "steel sheet",
		"ops": ["laser cutting", "bending", "deburring", "powder coating"],
	},
	"shaft": {"material": "steel bar", "ops": ["turning", "grinding", "heat treating", "inspection"]},
	"housing": {"material": "aluminium casting", "ops": ["milling", "drilling", "tapping", "inspection"]},
	"gear": {"material": "alloy steel bar", "ops": ["turning", "hobbing", "heat treating", "grinding"]},
	"cover": {"material": "abs pellets", "ops": ["injection molding", "trimming", "inspection"]},
	"gasket": {"material": "rubber sheet", "ops": ["die cutting", "inspection"]},
}
MACHINE_TYPES = {
	"laser cutting": "LASER",
	"bending": "BRAKE",
	"deburring": "DEBUR",
	"powder coating": "COAT",
	"turning": "LATHE",
	"grinding": "GRIND",
	"heat treating": "OVEN",
	"inspection": "CMM",
	"milling": "MILL",
	"drilling": "DRILL",
	"tapping": "TAP",
	"hobbing": "HOB",
	"injection molding": "MOLD",
	"trimming": "TRIM",
	"die cutting": "DIE",
}
ADJ = ["small", "large", "flanged", "slotted", "stepped", "ribbed", "thin", "heavy"]


def plant(rng, tag, n_parts):
	nodes, edges = [], []
	materials = sorted({f["material"] for f in FAMILIES.values()})
	for m in materials:
		nodes.append({"id": f"{tag}-mat-{m.replace(' ', '-')}", "type": "material", "name": m})
	ops = sorted(MACHINE_TYPES)
	for o in ops:
		nodes.append({"id": f"{tag}-op-{o.replace(' ', '-')}", "type": "operation", "name": o})
		for k in range(1, rng.randint(2, 3) + 1):
			mid = f"{tag}-{MACHINE_TYPES[o]}-{k:02d}"
			nodes.append({"id": mid, "type": "machine", "name": f"{MACHINE_TYPES[o]} {k:02d}"})
			edges.append([f"{tag}-op-{o.replace(' ', '-')}", "runs_on", mid])
	fams = sorted(FAMILIES)
	for k in range(1, n_parts + 1):
		fam = fams[(k - 1) % len(fams)]
		pid = f"{tag}-part-{k:03d}"
		nodes.append({"id": pid, "type": "part", "name": f"{rng.choice(ADJ)} {fam}"})
		mat = FAMILIES[fam]["material"] if rng.random() > 0.1 else rng.choice(materials)
		edges.append([pid, "made_of", f"{tag}-mat-{mat.replace(' ', '-')}"])
		for o in FAMILIES[fam]["ops"]:
			if rng.random() > 0.1:
				edges.append([pid, "requires", f"{tag}-op-{o.replace(' ', '-')}"])
		if rng.random() < 0.15:
			edges.append([pid, "requires", f"{tag}-op-{rng.choice(ops).replace(' ', '-')}"])
	seen = set()
	edges = [e for e in edges if not (tuple(e) in seen or seen.add(tuple(e)))]
	return nodes, edges


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	tail_type = {"made_of": "material", "requires": "operation", "runs_on": "machine"}
	for s, tag, n_parts, n_queries in (("dev", "PA", 48, 30), ("test", "PB", 72, 45)):
		nodes, edges = plant(rng, tag, n_parts)
		held = rng.sample(edges, n_queries)
		held_set = {tuple(e) for e in held}
		known = [e for e in edges if tuple(e) not in held_set]
		types = {n["id"]: n["type"] for n in nodes}
		for k, (h, r, t) in enumerate(held, start=1):
			other_true = {e[2] for e in edges if e[0] == h and e[1] == r and e[2] != t}
			candidates = sorted(n for n, ty in types.items() if ty == tail_type[r] and n not in other_true)
			rows.append(
				{
					"id": f"gml-{s}-{k:03d}",
					"split": s,
					"group": tag,
					"input": {
						"nodes": nodes,
						"edges": known,
						"query": {"head": h, "relation": r},
						"candidates": candidates,
					},
					"reference": {"tail": t},
				}
			)
	return rows
