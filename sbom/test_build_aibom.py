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

"""Tests for build_aibom.py. Standard library only: python -m unittest discover -s sbom"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_aibom

REGISTRY = build_aibom.load_registry(build_aibom.HERE / "ai-models.json")
RUNS_ROOT = build_aibom.HERE.parent / "benchmarks" / "results"
DIGEST = "f" * 64
IMAGE = "a" * 64


def write_run(root: Path, name: str, model: str, harness: str = "aider", notes: dict | None = None) -> Path:
	run = root / name
	run.mkdir(parents=True)
	manifest = {
		"bench_version": "0.1.0",
		"foames_commit": "0123456789abcdef0123456789abcdef01234567",
		"source": {"dirty": False},
		"platform": "Linux-x86_64",
		"started_at": "2026-12-26T10:00:00+00:00",
		"tasks": ["counter-reset", "oee-unknown-time"],
		"agents": [
			{"name": f"agent-{name}", "model": model, "tier": "oss", "harness": harness, "sandbox": "docker"}
		],
	}
	(run / "manifest.json").write_text(json.dumps(manifest))
	results = [
		{"task": "counter-reset", "scores": {"success": True, "composite": 0.9}},
		{"task": "oee-unknown-time", "scores": {"success": False, "composite": 0.3}},
	]
	(run / "results.jsonl").write_text("\n".join(json.dumps(r) for r in results) + "\n")
	for key, value in (notes or {}).items():
		(run / key).write_text(value if isinstance(value, str) else json.dumps(value))
	return run


def ollama_notes(model: str) -> dict:
	return {
		"model-digest.txt": f"Ollama {model} digest {DIGEST[:12]}, pulled 2026-12-26\n",
		"model-manifest.json": {
			"name": model,
			"digest": DIGEST,
			"details": {"family": "olmo3", "quantization_level": "Q4_K_M"},
		},
		"aider-version.txt": "aider 0.86.2\n",
		"ollama-version.txt": "ollama version is 0.40.16\n",
		"image-id.txt": f"sha256:{IMAGE}\n",
		"environment.txt": "GitHub-hosted runner (4 vCPU, 15 GB, CPU only)\n",
	}


def build(run: dict) -> dict:
	return build_aibom.build_aibom(run, REGISTRY, tool_version="0.0.1")


def by_ref(bom: dict) -> dict:
	return {c["bom-ref"]: c for c in bom["components"]}


def props(component: dict) -> dict:
	out = {}
	for p in component.get("properties") or []:
		out.setdefault(p["name"].removeprefix(build_aibom.PREFIX), []).append(p["value"])
	return out


class LocalModelRun(unittest.TestCase):
	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		root = Path(self.tmp.name)
		self.run_dir = write_run(
			root, "olmo", "ollama_chat/olmo-3:7b-instruct", notes=ollama_notes("olmo-3:7b-instruct")
		)
		self.run = build_aibom.read_bench_run(self.run_dir)
		self.bom = build_aibom.build_aibom(self.run, REGISTRY, tool_version="0.0.1")

	def tearDown(self):
		self.tmp.cleanup()

	def test_model_is_pinned_by_the_full_manifest_digest(self):
		model = self.bom["components"][0]
		self.assertEqual(model["type"], "machine-learning-model")
		self.assertEqual(model["hashes"], [{"alg": "SHA-256", "content": DIGEST}])
		self.assertEqual(props(model)["model.revision.certainty"], ["pinned"])
		self.assertEqual(model["manufacturer"]["address"]["country"], "US")
		self.assertEqual(model["licenses"][0]["license"]["id"], "Apache-2.0")
		self.assertEqual(props(model)["model.details.quantization_level"], ["Q4_K_M"])

	def test_published_training_data_and_teachers(self):
		refs = by_ref(self.bom)
		model_ref = self.bom["components"][0]["bom-ref"]
		datasets = [d["ref"] for d in self.bom["components"][0]["modelCard"]["modelParameters"]["datasets"]]
		self.assertIn(f"{model_ref}:training", datasets)
		self.assertTrue(any(refs[r].get("externalReferences") for r in datasets))
		synthetic = f"{model_ref}:training:synthetic"
		self.assertIn(synthetic, datasets)
		deps = {d["ref"]: d.get("dependsOn", []) for d in self.bom["dependencies"]}
		teachers = deps[synthetic]
		self.assertTrue(teachers)
		countries = {refs[t]["supplier"]["address"]["country"] for t in teachers}
		self.assertIn("CN", countries)  # Olmo 3's mid-training used Qwen models
		self.assertTrue(all(refs[t]["scope"] == "excluded" for t in teachers))

	def test_local_runtime_container_hardware_and_tasks(self):
		refs = by_ref(self.bom)
		self.assertEqual(refs["runtime:ollama"]["version"], "0.40.16")
		self.assertEqual(refs["harness:aider"]["purl"], "pkg:pypi/aider-chat@0.86.2")
		self.assertEqual(refs["container:sandbox"]["hashes"][0]["content"], IMAGE)
		self.assertIn("4 vCPU", refs["hardware:runner"]["description"])
		self.assertNotIn("services", self.bom)
		evaluation = [c for c in self.bom["components"] if c["bom-ref"].startswith("evaluation:")]
		self.assertEqual(len(evaluation), 2)
		root_deps = {d["ref"]: d for d in self.bom["dependencies"]}[build_aibom.RUN_REF]["dependsOn"]
		self.assertIn("runtime:ollama", root_deps)

	def test_scores_come_from_the_run(self):
		metrics = self.bom["components"][0]["modelCard"]["quantitativeAnalysis"]["performanceMetrics"]
		self.assertEqual(metrics[0]["value"], "1/2")
		self.assertEqual(metrics[1]["value"], "0.600")

	def test_citations_split_run_facts_from_registry_facts(self):
		citations = {c["bom-ref"]: c for c in self.bom["citations"]}
		self.assertIn("/components/0", citations["citation:registry"]["pointers"])
		self.assertNotIn("/components/0", citations["citation:run"]["pointers"])
		self.assertEqual(citations["citation:registry"]["attributedTo"], build_aibom.SUPPLIER_REF)

	def test_rebuilding_the_same_run_gives_the_same_document(self):
		again = build_aibom.build_aibom(
			build_aibom.read_bench_run(self.run_dir), REGISTRY, tool_version="0.0.1"
		)
		self.assertEqual(json.dumps(self.bom, sort_keys=True), json.dumps(again, sort_keys=True))
		self.assertEqual(self.bom["metadata"]["timestamp"], "2026-12-26T10:00:00Z")


class HostedAndUnknownModels(unittest.TestCase):
	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.root = Path(self.tmp.name)

	def tearDown(self):
		self.tmp.cleanup()

	def test_hosted_model_has_a_service_and_a_provider_controlled_revision(self):
		model = "nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b"
		notes = {"model-digest.txt": f"API model id {model}, called 2026-11-16 (the provider may update it)"}
		bom = build_aibom.build_aibom(
			build_aibom.read_bench_run(write_run(self.root, "nim", model, notes=notes)),
			REGISTRY,
			tool_version="0",
		)
		self.assertEqual(bom["services"][0]["provider"]["name"], "NVIDIA Corporation")
		model_c = bom["components"][0]
		self.assertEqual(props(model_c)["model.revision.certainty"], ["provider-controlled"])
		self.assertNotIn("hashes", model_c)
		self.assertEqual(model_c["pedigree"]["ancestors"][0]["supplier"]["address"]["country"], "US")
		unknown = {p["value"] for p in bom["metadata"]["properties"]}
		self.assertIn("Model hash value", unknown)
		self.assertIn("Infrastructure hardware (inference)", unknown)

	def test_unregistered_model_is_recorded_as_unknown(self):
		bom = build_aibom.build_aibom(
			build_aibom.read_bench_run(write_run(self.root, "x", "ollama_chat/not-a-model:1b")),
			REGISTRY,
			tool_version="0",
		)
		model = bom["components"][0]
		self.assertEqual(props(model)["registry.missing"], ["true"])
		self.assertEqual(props(model)["training-data.disclosure"], ["unknown"])
		self.assertEqual(props(model)["model.revision.certainty"], ["unknown"])
		self.assertNotIn("manufacturer", model)

	def test_calibration_runs_without_a_model_are_skipped(self):
		run = write_run(self.root, "calibration", "")
		self.assertIsNone(build_aibom.read_bench_run(run))

	def test_each_agent_of_a_multi_agent_run_gets_its_own_record(self):
		run = write_run(self.root, "pair", "ollama_chat/olmo-3:7b-instruct")
		manifest = json.loads((run / "manifest.json").read_text())
		manifest["agents"] = [
			{"name": "noop", "model": ""},
			{"name": "olmo", "model": "ollama_chat/olmo-3:7b-instruct", "harness": "aider"},
			{"name": "granite", "model": "ollama_chat/ibm/granite4:tiny-h", "harness": "aider"},
		]
		(run / "manifest.json").write_text(json.dumps(manifest))
		rows = [
			{"agent": "noop", "task": "counter-reset", "scores": {"success": False}},
			{"agent": "olmo", "task": "counter-reset", "scores": {"success": True}},
			{"agent": "granite", "task": "counter-reset", "scores": {"success": False}},
			{"agent": "granite", "task": "oee-unknown-time", "scores": {"success": False}},
		]
		(run / "results.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
		records = build_aibom.read_bench_runs(run)
		self.assertEqual([r["id"] for r in records], ["pair-olmo", "pair-granite"])
		self.assertEqual([r["metrics"][0]["value"] for r in records], ["1/1", "0/2"])
		self.assertEqual(build_aibom.read_bench_run(run)["model"], "ollama_chat/olmo-3:7b-instruct")

	def test_notes_for_another_model_are_ignored(self):
		notes = ollama_notes("olmo-3:7b-instruct")
		revision = build_aibom.parse_revision(
			"ollama_chat/ibm/granite4:tiny-h", notes["model-digest.txt"], notes["model-manifest.json"]
		)
		self.assertEqual(
			(revision["kind"], revision["certainty"], revision["sha256"]), ("unknown", "unknown", None)
		)

	def test_a_multi_agent_run_keeps_each_models_details_and_revision_apart(self):
		notes = ollama_notes("olmo-3:7b-instruct")
		run = write_run(self.root, "pair", "ollama_chat/olmo-3:7b-instruct", notes=notes)
		manifest = json.loads((run / "manifest.json").read_text())
		manifest["agents"] = [
			{"name": "olmo", "model": "ollama_chat/olmo-3:7b-instruct", "harness": "aider"},
			{"name": "granite", "model": "ollama_chat/ibm/granite4:tiny-h", "harness": "aider"},
		]
		(run / "manifest.json").write_text(json.dumps(manifest))
		olmo, granite = build_aibom.read_bench_runs(run)
		self.assertEqual(olmo["model_details"]["family"], "olmo3")
		self.assertEqual(olmo["revision"]["certainty"], "pinned")
		self.assertEqual(granite["model_details"], {})
		self.assertEqual(granite["revision"]["certainty"], "unknown")
		granite_props = props(by_ref(build(granite))[f"model:{build_aibom.slug(granite['model'])}"])
		self.assertNotIn("model.details.family", granite_props)

	def test_a_hosted_note_for_another_model_is_ignored(self):
		note = "API model id gemini/gemini-3.8-flash, called 2026-11-16 (the provider may update it)"
		other = build_aibom.parse_revision("nvidia_nim/openai/gpt-oss-20b", note, None)
		self.assertEqual((other["certainty"], other["date"]), ("unknown", None))
		own = build_aibom.parse_revision("gemini/gemini-3.8-flash", note, None)
		self.assertEqual((own["certainty"], own["date"]), ("provider-controlled", "2026-11-16"))

	def test_runs_with_one_folder_name_get_different_serial_numbers(self):
		first = build_aibom.read_bench_run(
			write_run(self.root / "a", "trial", "ollama_chat/olmo-3:7b-instruct")
		)
		second = dict(first, started_at="2026-12-27T10:00:00Z")
		self.assertNotEqual(build(first)["serialNumber"], build(second)["serialNumber"])

	def test_short_digest_alone_is_a_digest_prefix(self):
		revision = build_aibom.parse_revision(
			"ollama_chat/codegemma:7b", "Ollama codegemma:7b digest 0c96700aaada, pulled 2026-11-16", None
		)
		self.assertEqual(
			(revision["certainty"], revision["value"], revision["sha256"]),
			("digest-prefix", "0c96700aaada", None),
		)

	def test_same_run_name_on_two_days_gets_two_file_names(self):
		first = write_run(self.root / "2026-11-16" / "runs", "trial", "ollama_chat/olmo-3:7b-instruct")
		second = write_run(self.root / "2026-12-27" / "runs", "trial", "ollama_chat/olmo-3:7b-instruct")
		records = [(p, build_aibom.read_bench_run(p)) for p in (first, second)]
		names = [name for name, _run in build_aibom.output_names(records)]
		self.assertEqual(names, ["2026-11-16-trial.aibom.cdx.json", "2026-12-27-trial.aibom.cdx.json"])

	def test_a_run_gets_the_same_sbom_when_built_with_a_namesake(self):
		model = "ollama_chat/olmo-3:7b-instruct"
		first = write_run(self.root / "2026-11-16" / "runs", "trial", model)
		second = write_run(self.root / "2026-12-27" / "runs", "trial", model)
		alone = build(build_aibom.read_bench_run(first))
		together = build_aibom.output_names([(p, build_aibom.read_bench_run(p)) for p in (first, second)])
		self.assertEqual(build(together[0][1]), alone)

	def test_ollama_note_without_a_digest_leaves_the_revision_unknown(self):
		revision = build_aibom.parse_revision(
			"ollama_chat/olmo-3:7b-instruct", "Ollama olmo-3:7b-instruct digest , pulled 2026-12-26", None
		)
		self.assertEqual((revision["kind"], revision["certainty"]), ("unknown", "unknown"))
		self.assertEqual(revision["date"], "2026-12-26")

	def test_ai_task_result(self):
		path = self.root / "result.json"
		path.write_text(
			json.dumps(
				{
					"format": "foames-ai-tasks/result/1",
					"task": {"id": "text-classification", "version": "1"},
					"model": {"name": "ollama_chat/olmo-3:7b-instruct", "revision": "sha256:" + DIGEST},
					"adapter": {"spec": "ollama", "version": "1.0"},
					"hardware": {"platform": "Linux", "cpu_count": 4},
					"dataset": {
						"id": "downtime-reasons",
						"version": "1",
						"sha256": "b" * 64,
						"license": "Apache-2.0",
						"source": {"type": "synthetic", "description": "Generated downtime notes."},
						"split": "test",
						"items": 200,
					},
					"primary": {"metric": "macro_f1", "value": 0.71, "ci95": [0.65, 0.77]},
					"date": "2026-12-27T00:00:00Z",
				}
			)
		)
		found = build_aibom.discover([self.root])
		self.assertEqual(found, [("foames-ai-tasks", path)])
		# A second result of the same task, model and date gets its own SBOM name.
		twin = self.root / "rerun" / "result.json"
		twin.parent.mkdir()
		twin.write_text(path.read_text().replace('"items": 200', '"items": 199'))
		ids = {build_aibom.read_ai_task_result(p)["id"] for p in (path, twin)}
		self.assertEqual(len(ids), 2)
		bom = build_aibom.build_aibom(build_aibom.read_ai_task_result(path), REGISTRY, tool_version="0")
		model = bom["components"][0]
		self.assertEqual(model["hashes"][0]["content"], DIGEST)
		metric = model["modelCard"]["quantitativeAnalysis"]["performanceMetrics"][0]
		self.assertEqual(metric["confidenceInterval"], {"lowerBound": "0.65", "upperBound": "0.77"})
		evaluation = by_ref(bom)["evaluation:0"]
		self.assertEqual(evaluation["hashes"][0]["content"], "b" * 64)
		self.assertEqual(props(evaluation)["evaluation.items"], ["200"])


class Registry(unittest.TestCase):
	def test_entries_are_consistent(self):
		orgs = REGISTRY["organizations"]
		levels = set(REGISTRY["disclosure_levels"])
		ids = [m["id"] for m in REGISTRY["models"]]
		self.assertEqual(len(ids), len(set(ids)), "duplicate model ids")
		for model in REGISTRY["models"]:
			with self.subTest(model=model["id"]):
				self.assertIn(model["producer"], orgs)
				self.assertIn(model["weights"], ("open", "closed"))
				self.assertIn(model["training_data"]["disclosure"], levels)
				for other in model.get("ancestors", []) + model.get("teachers", []):
					self.assertIn(other["producer"], orgs)
				for co in model.get("co_producers", []):
					self.assertIn(co, orgs)
		for key, service in REGISTRY["services"].items():
			with self.subTest(service=key):
				self.assertIn(service["provider"], orgs)

	def test_every_published_run_model_is_registered(self):
		missing = set()
		for kind, path in build_aibom.discover(sorted(RUNS_ROOT.glob("*/runs"))):
			found = (
				build_aibom.read_bench_runs(path)
				if kind == "foames-bench"
				else [build_aibom.read_ai_task_result(path)]
			)
			missing.update(run["model"] for run in found if run["model"] not in REGISTRY["_by_id"])
		self.assertEqual(missing, set())

	def test_every_agent_model_with_a_model_id_resolves(self):
		agents = json.loads((build_aibom.HERE.parent / "benchmarks" / "agents.json").read_text())["agents"]
		for name in (
			"aider-ollama-olmo3-7b-instruct",
			"aider-ollama-olmo3-7b-think",
			"aider-ollama-granite4-tiny-h",
		):
			agent = {a["name"]: a for a in agents}[name]
			self.assertIn(agent["model"], REGISTRY["_by_id"], name)


class Coverage(unittest.TestCase):
	def test_report_has_one_row_per_model(self):
		with tempfile.TemporaryDirectory() as tmp:
			root = Path(tmp)
			a = write_run(root, "a", "ollama_chat/olmo2:13b", notes=ollama_notes("olmo2:13b"))
			b = write_run(root, "b", "ollama_chat/olmo2:13b", notes=ollama_notes("olmo2:13b"))
			c = write_run(root, "c", "ollama_chat/mistral:7b")
			boms = [
				(p.name, build_aibom.build_aibom(build_aibom.read_bench_run(p), REGISTRY, tool_version="0"))
				for p in (a, b, c)
			]
		report = build_aibom.coverage_report(boms)
		self.assertEqual(report.count("OLMo 2 13B Instruct"), 1)
		self.assertIn("| none |", report)
		coverage = build_aibom.coverage_of(boms[0][1])
		self.assertTrue(coverage["Model hash value"])
		self.assertFalse(coverage["Dataset sensitivity"])
		self.assertTrue(coverage["Dataset provenance"])


@unittest.skipUnless(
	__import__("importlib").util.find_spec("cyclonedx"), "needs cyclonedx-python-lib[json-validation]"
)
class Schema(unittest.TestCase):
	def test_built_boms_validate(self):
		with tempfile.TemporaryDirectory() as tmp:
			root = Path(tmp)
			run = write_run(
				root, "olmo", "ollama_chat/olmo-3:7b-instruct", notes=ollama_notes("olmo-3:7b-instruct")
			)
			bom = build_aibom.build_aibom(build_aibom.read_bench_run(run), REGISTRY, tool_version="0")
			self.assertIsNone(build_aibom.validate(bom))


if __name__ == "__main__":
	unittest.main()
