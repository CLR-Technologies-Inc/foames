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

"""Build a CycloneDX 1.7 AI SBOM (ML-BOM) for each FoaMES benchmark run.

A benchmark score says how a model did; the AI SBOM says what was measured. For each run it records:

- the model: its producer and the producer's country, the exact revision the run used (an Ollama
  digest, or an API model id and the date it was called), open or closed weights, license, the models
  it was derived from (`pedigree.ancestors`) and the run's scores (`modelCard.quantitativeAnalysis`);
- the model's training data, as far as the producer publishes it: published datasets as `data`
  components, otherwise one component that says how much is disclosed, and a synthetic-data component
  that depends on each teacher model whose outputs the producer says it trained on;
- the inference service (the provider's API, a router, or Ollama on the same runner), the agent
  harness, the sandbox container image, the runner hardware and the evaluation data (the benchmark
  tasks, or the dataset of a manufacturing AI task with its hash and license);
- `citations` saying which facts came from the run's own files and which from the maintainers'
  provenance registry, `sbom/ai-models.json`, and a property listing each G7 "SBOM for AI" minimum
  element that has no value, so a gap is recorded as unknown rather than left out.

It reads `foames_bench` run folders (`manifest.json`, `results.jsonl` and the note files the agent
benchmark workflow writes) and `foames-ai-tasks/result/1` result files. Standard library only.

    python sbom/build_aibom.py --runs benchmarks/results/2026-11-16/runs --out-dir dist/aibom --coverage dist/aibom/coverage.md
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import hashlib
import json
import re
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build_sbom  # same folder: shares the schema constants and the validator

SPEC_VERSION = build_sbom.SPEC_VERSION
REPO_URL = build_sbom.REPO_URL
SUPPLIER = build_sbom.SUPPLIER
SUPPLIER_REF = build_sbom.SUPPLIER_REF
TOOL_REF = "tool:foames-aibom-builder"
REGISTRY_REF = "registry:ai-models"
RUN_REF = "run"
PREFIX = "foames:aibom:"
AI_TASKS_FORMAT = "foames-ai-tasks/result/"

# G7 Cybersecurity Working Group, "Software Bill of Materials (SBOM) for AI - Minimum Elements"
# (12 May 2026): the model and dataset clusters, which are the ones a benchmark run can fill in.
G7_MODEL_ELEMENTS = (
	"Model name",
	"Model identifier",
	"Model version",
	"Model timestamp",
	"Model producer",
	"Model description",
	"Model hash value",
	"Model hash algorithm",
	"Model properties",
	"Model input-output properties",
	"Model training properties",
	"Model license",
	"Model external references",
)
G7_DATASET_ELEMENTS = (
	"Dataset name",
	"Dataset description",
	"Dataset content",
	"Dataset identifier",
	"Dataset hash",
	"Dataset provenance",
	"Dataset statistical properties",
	"Dataset sensitivity",
	"Dataset dependency relationship",
	"Dataset license",
)

SERVICE_BY_PREFIX = (
	("ollama_chat/", "github-runner"),
	("ollama/", "github-runner"),
	("nvidia_nim/", "nvidia-nim"),
	("gemini/", "gemini-api"),
	("openrouter/", "openrouter"),
	("claude-", "claude-subscription"),
)


def slug(text: str) -> str:
	return re.sub(r"[^A-Za-z0-9._-]+", "-", str(text)).strip("-").lower() or "x"


def read_text(path: Path) -> str | None:
	try:
		return path.read_text(encoding="utf-8").strip()  # NOSONAR (operator-supplied paths, build-time CLI)
	except OSError:
		return None


def load_json(path: Path) -> dict:
	return build_sbom.load_json(path)


def load_registry(path: Path) -> dict:
	registry = load_json(path)
	registry["_by_id"] = {m["id"]: m for m in registry.get("models") or []}
	return registry


def iso(moment: str | None) -> str | None:
	"""A run timestamp as CycloneDX wants it (UTC, no fraction), or None."""
	if not moment:
		return None
	try:
		parsed = dt.datetime.fromisoformat(moment.replace("Z", "+00:00"))
	except ValueError:
		return None
	if parsed.tzinfo is None:
		parsed = parsed.replace(tzinfo=dt.timezone.utc)
	return parsed.astimezone(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


# --- reading runs -------------------------------------------------------------------------------


def parse_revision(model: str, digest_note: str | None, manifest_note: dict | None) -> dict:
	"""What the run says about the exact model revision: kind, value, full hash and certainty."""
	revision = {"kind": "unknown", "value": None, "sha256": None, "date": None, "certainty": "unknown"}
	if manifest_note and manifest_note.get("digest"):
		full = str(manifest_note["digest"]).removeprefix("sha256:")
		revision.update(kind="ollama-manifest", value=full[:12], sha256=full, certainty="pinned")
	if digest_note:
		date = re.search(r"(\d{4}-\d{2}-\d{2})", digest_note)
		revision["date"] = date.group(1) if date else None
		short = re.search(r"digest ([0-9a-f]{6,64})", digest_note)
		if short and revision["kind"] == "unknown":
			revision.update(kind="ollama-digest", value=short.group(1), certainty="pinned")
			if len(short.group(1)) == 64:
				revision["sha256"] = short.group(1)
		elif revision["kind"] == "unknown" and digest_note.lstrip().startswith("Ollama"):
			# A local Ollama model whose digest the run could not read: the revision stays unknown.
			pass
		elif revision["kind"] == "unknown":
			# A hosted model: the id is all the run has, and the provider may change what is behind it.
			revision.update(kind="api-model-id", value=model, certainty="provider-controlled")
	return revision


def harness_version(harness: str, notes: dict) -> str | None:
	if harness == "aider" and notes.get("aider-version"):
		found = re.search(r"(\d+\.\d+\.\d+)", notes["aider-version"])
		return found.group(1) if found else None
	if harness == "claude-code" and notes.get("model-digest"):
		found = re.search(r"Claude Code (\d+\.\d+\.\d+)", notes["model-digest"])
		return found.group(1) if found else None
	return None


def read_bench_runs(run_dir: Path) -> list[dict]:
	"""A foames_bench run folder as neutral records, one for each agent that used a model.

	The calibration agents (reference and no-op) use no model, so they get no record. A run of
	several agents gets one record per agent, scored on that agent's rows only.
	"""
	manifest = load_json(run_dir / "manifest.json")
	agents = [a for a in manifest.get("agents") or [] if a.get("model")]
	if not agents:
		return []
	notes = {
		name: read_text(run_dir / f"{name}.txt")
		for name in ("model-digest", "aider-version", "ollama-version", "image-id", "environment")
	}
	model_manifest = None
	if (run_dir / "model-manifest.json").exists():
		model_manifest = load_json(run_dir / "model-manifest.json")
	rows = []
	results_path = run_dir / "results.jsonl"
	if results_path.exists():
		for line in results_path.read_text(encoding="utf-8").splitlines():  # NOSONAR
			if line.strip():
				rows.append(json.loads(line))
	records = []
	for agent in agents:
		results = [r for r in rows if r.get("agent") in (None, agent.get("name"))]
		run_id = run_dir.name if len(agents) == 1 else f"{run_dir.name}-{agent.get('name')}"
		records.append(_bench_record(run_id, manifest, agent, results, notes, model_manifest))
	return records


def read_bench_run(run_dir: Path) -> dict | None:
	"""The first record of a foames_bench run folder, or None when no agent in it used a model."""
	records = read_bench_runs(run_dir)
	return records[0] if records else None


def _bench_record(
	run_id: str, manifest: dict, agent: dict, results: list[dict], notes: dict, model_manifest: dict | None
) -> dict:
	tasks = sorted({r.get("task") for r in results if r.get("task")} or set(manifest.get("tasks") or []))
	successes = sum(1 for r in results if (r.get("scores") or {}).get("success"))
	composites = [(r.get("scores") or {}).get("composite") for r in results]
	composites = [c for c in composites if isinstance(c, (int, float))]
	ollama = re.search(r"(\d+\.\d+\.\d+)", notes.get("ollama-version") or "")
	image = re.search(r"sha256:([0-9a-f]{64})", notes.get("image-id") or "")
	model = agent.get("model") or "unknown"
	harness = agent.get("harness") or "unknown"
	return {
		"kind": "foames-bench",
		"id": run_id,
		"agent": agent.get("name"),
		"tier": agent.get("tier"),
		"model": model,
		"harness": harness,
		"harness_version": harness_version(harness, notes),
		"sandbox": agent.get("sandbox"),
		"sandbox_image_sha256": image.group(1) if image else None,
		"runtime_version": ollama.group(1) if ollama else None,
		"revision": parse_revision(model, notes.get("model-digest"), model_manifest),
		"model_details": (model_manifest or {}).get("details") or {},
		"environment": notes.get("environment"),
		"platform": manifest.get("platform"),
		"started_at": iso(manifest.get("started_at")),
		"bench_version": manifest.get("bench_version"),
		"foames_commit": manifest.get("foames_commit"),
		"source_dirty": (manifest.get("source") or {}).get("dirty"),
		"tasks": tasks,
		"evaluation_data": [
			{
				"id": f"foames-bench/{task}",
				"name": f"foames-bench task {task}",
				"description": "Benchmark task with invented data and hidden tests, from the FoaMES repository.",
				"license": "Apache-2.0",
				"sha256": None,
				"source_url": f"{REPO_URL}/tree/{manifest.get('foames_commit') or 'main'}/benchmarks/tasks",
				"synthetic": True,
			}
			for task in tasks
		],
		"metrics": [
			{
				"type": "task success rate",
				"value": f"{successes}/{len(results)}",
				"slice": "all tasks in run",
			},
			*(
				[
					{
						"type": "mean composite score",
						"value": f"{sum(composites) / len(composites):.3f}",
						"slice": "all tasks in run",
					}
				]
				if composites
				else []
			),
		],
	}


def read_ai_task_result(path: Path) -> dict:
	"""A foames-ai-tasks result file (format foames-ai-tasks/result/1) as a neutral record."""
	result = load_json(path)
	model = result.get("model") or {}
	adapter = result.get("adapter") or {}
	dataset = result.get("dataset") or {}
	task = result.get("task") or {}
	hardware = result.get("hardware") or {}
	revision_value = model.get("revision")
	revision = {"kind": "adapter-reported", "value": revision_value, "sha256": None, "date": None}
	revision["certainty"] = "reported" if revision_value else "unknown"
	if revision_value and re.fullmatch(r"(sha256:)?[0-9a-f]{64}", str(revision_value)):
		revision["sha256"] = str(revision_value).removeprefix("sha256:")
		revision["certainty"] = "pinned"
	metrics = []
	for key in ("primary", "secondary"):
		scores = result.get(key) or result.get(f"{key}_scores") or []
		if isinstance(scores, dict):
			scores = [scores]
		for score in scores:
			if isinstance(score, dict) and score.get("value") is not None:
				entry = {
					"type": str(score.get("metric") or score.get("name") or key),
					"value": str(score["value"]),
				}
				ci = score.get("ci95") or score.get("ci")
				if isinstance(ci, (list, tuple)) and len(ci) == 2:
					entry["confidenceInterval"] = {"lowerBound": str(ci[0]), "upperBound": str(ci[1])}
				entry["slice"] = f"{task.get('id')} {dataset.get('split') or ''}".strip()
				metrics.append(entry)
	source = dataset.get("source") or {}
	# Task, model and date name the result; the file's own hash keeps two such results apart.
	digest = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
	return {
		"kind": "foames-ai-tasks",
		"id": f"{task.get('id', 'task')}-{slug(model.get('name', 'model'))}-{slug(result.get('date', ''))}-{digest}",
		"agent": adapter.get("spec"),
		"tier": None,
		"model": model.get("name") or "unknown",
		"harness": adapter.get("spec") or "adapter",
		"harness_version": adapter.get("version"),
		"sandbox": None,
		"sandbox_image_sha256": None,
		"runtime_version": None,
		"revision": revision,
		"model_details": {},
		"environment": ", ".join(
			f"{k}={v}" for k, v in sorted(hardware.items()) if not isinstance(v, (dict, list))
		),
		"platform": hardware.get("platform"),
		"started_at": iso(result.get("date")),
		"bench_version": None,
		"foames_commit": None,
		"source_dirty": None,
		"tasks": [task.get("id")] if task.get("id") else [],
		"evaluation_data": [
			{
				"id": f"{dataset.get('id')}@{dataset.get('version')}",
				"name": str(dataset.get("id") or "dataset"),
				"description": source.get("description") or "Evaluation dataset of a manufacturing AI task.",
				"license": dataset.get("license"),
				"sha256": dataset.get("sha256"),
				"source_url": source.get("url"),
				"synthetic": source.get("type") == "synthetic",
				"split": dataset.get("split"),
				"items": dataset.get("items"),
			}
		]
		if dataset
		else [],
		"metrics": metrics,
	}


# --- building the BOM ---------------------------------------------------------------------------


def org_entity(registry: dict, key: str | None, ref_prefix: str = "org") -> dict | None:
	org = (registry.get("organizations") or {}).get(key or "")
	if not org:
		return None
	entity = {"bom-ref": f"{ref_prefix}:{key}", "name": org["name"]}
	if org.get("url"):
		entity["url"] = [org["url"]]
	if org.get("country"):
		entity["address"] = {"country": org["country"]}
	return entity


def org_label(registry: dict, key: str | None) -> str:
	org = (registry.get("organizations") or {}).get(key or "") or {}
	return f"{org.get('name', key or 'unknown')} ({org.get('country') or 'country unknown'})"


def license_entry(value: str | None) -> list[dict]:
	if not value:
		return []
	if value.startswith("LicenseRef-") or not re.fullmatch(r"[A-Za-z0-9.+-]+", value):
		return [{"license": {"name": value, "acknowledgement": "declared"}}]
	return [{"license": {"id": value, "acknowledgement": "declared"}}]


def prop(name: str, value) -> dict:
	return {"name": PREFIX + name, "value": str(value)}


def service_key(run: dict) -> str | None:
	for prefix, key in SERVICE_BY_PREFIX:
		if run["model"].startswith(prefix):
			return key
	return None


def model_entry(run: dict, registry: dict) -> dict:
	entry = registry["_by_id"].get(run["model"])
	if entry is None:
		return {
			"id": run["model"],
			"name": run["model"],
			"producer": None,
			"weights": None,
			"license": None,
			"training_data": {"disclosure": "unknown", "summary": None},
			"teachers": [],
			"verified": False,
			"_unregistered": True,
		}
	return entry


def build_aibom(run: dict, registry: dict, *, tool_version: str) -> dict:
	entry = model_entry(run, registry)
	model_ref = f"model:{slug(run['model'])}"
	revision = run["revision"]
	timestamp = run["started_at"] or build_sbom.build_timestamp()
	unknown: list[str] = []

	producer = org_entity(registry, entry.get("producer"))
	model = {
		"type": "machine-learning-model",
		"bom-ref": model_ref,
		"name": entry.get("name") or run["model"],
		"description": f"Model id in the run: {run['model']}",
	}
	if revision.get("value"):
		model["version"] = str(revision["value"])
	if producer:
		model["manufacturer"] = copy.deepcopy(producer)
		model["supplier"] = copy.deepcopy(producer)
	if license_entry(entry.get("license")):
		model["licenses"] = license_entry(entry.get("license"))
	if revision.get("sha256"):
		model["hashes"] = [{"alg": "SHA-256", "content": revision["sha256"]}]
	refs = []
	if entry.get("model_card"):
		refs.append({"type": "model-card", "url": entry["model_card"]})
	for source in entry.get("sources") or []:
		if source != entry.get("model_card"):
			refs.append({"type": "documentation", "url": source})
	if refs:
		model["externalReferences"] = refs

	ancestors = []
	for i, ancestor in enumerate(entry.get("ancestors") or []):
		node = {
			"type": "machine-learning-model",
			"bom-ref": f"{model_ref}:ancestor:{i}",
			"name": ancestor["name"],
			"description": ancestor.get("relation") or "ancestor",
		}
		supplier = org_entity(registry, ancestor.get("producer"), "org")
		if supplier:
			supplier["bom-ref"] = f"{node['bom-ref']}:supplier"
			node["supplier"] = supplier
		ancestors.append(node)
	if ancestors:
		model["pedigree"] = {"ancestors": ancestors}

	properties = [
		prop("model.id", run["model"]),
		prop("model.revision.kind", revision["kind"]),
		prop("model.revision.certainty", revision["certainty"]),
		prop("model.weights", entry.get("weights") or "unknown"),
		prop("model.producer.country", (producer or {}).get("address", {}).get("country", "unknown")),
		prop("training-data.disclosure", (entry.get("training_data") or {}).get("disclosure", "unknown")),
		prop("registry.verified", str(bool(entry.get("verified"))).lower()),
	]
	if revision.get("date"):
		properties.append(prop("model.revision.date", revision["date"]))
	if entry.get("parameters"):
		properties.append(prop("model.parameters", entry["parameters"]))
	if entry.get("released"):
		properties.append(prop("model.released", entry["released"]))
	for co in entry.get("co_producers") or []:
		properties.append(prop("model.co-producer", org_label(registry, co)))
	for ancestor in entry.get("ancestors") or []:
		properties.append(
			prop("model.ancestor", f"{ancestor['name']}, {org_label(registry, ancestor.get('producer'))}")
		)
	for teacher in entry.get("teachers") or []:
		properties.append(
			prop("model.teacher", f"{teacher['name']}, {org_label(registry, teacher.get('producer'))}")
		)
	if entry.get("teachers_note"):
		properties.append(prop("model.teachers.note", entry["teachers_note"]))
	properties.append(prop("training.compute", entry.get("compute") or "unknown"))
	if entry.get("_unregistered"):
		properties.append(prop("registry.missing", "true"))
	for key, value in sorted((run.get("model_details") or {}).items()):
		if isinstance(value, (str, int, float)):
			properties.append(prop(f"model.details.{key}", value))
	model["properties"] = properties

	# Training data: published datasets, or one component that states the disclosure.
	training = entry.get("training_data") or {}
	data_components = []
	for i, dataset in enumerate(training.get("datasets") or []):
		component = {
			"type": "data",
			"bom-ref": f"{model_ref}:training:{i}",
			"name": dataset["name"],
			"data": [
				{
					"type": "dataset",
					"name": dataset["name"],
					"description": "Training data published by the model producer.",
				}
			],
		}
		if producer:
			component["data"][0]["governance"] = {"owners": [{"organization": copy.deepcopy(producer)}]}
			component["data"][0]["governance"]["owners"][0]["organization"]["bom-ref"] = (
				f"{component['bom-ref']}:owner"
			)
		if dataset.get("url"):
			component["externalReferences"] = [{"type": "distribution", "url": dataset["url"]}]
		if license_entry(dataset.get("license")):
			component["licenses"] = license_entry(dataset.get("license"))
		data_components.append(component)
	disclosure = training.get("disclosure", "unknown")
	summary = training.get("summary") or "The producer has not described the training data."
	overall = {
		"type": "data",
		"bom-ref": f"{model_ref}:training",
		"name": f"Training data of {model['name']}",
		"description": f"Disclosure: {disclosure}. {summary}",
		"data": [{"type": "dataset", "name": f"Training data of {model['name']}", "description": summary}],
		"properties": [prop("training-data.disclosure", disclosure)],
	}
	data_components.insert(0, overall)

	teacher_components = []
	for i, teacher in enumerate(entry.get("teachers") or []):
		node = {
			"type": "machine-learning-model",
			"bom-ref": f"{model_ref}:teacher:{i}",
			"name": teacher["name"],
			"scope": "excluded",
			"description": "Teacher model: the producer says it trained on data this model generated.",
			"properties": [prop("role", "teacher")],
		}
		supplier = org_entity(registry, teacher.get("producer"))
		if supplier:
			supplier["bom-ref"] = f"{node['bom-ref']}:supplier"
			node["supplier"] = supplier
		teacher_components.append(node)
	synthetic = None
	if teacher_components:
		synthetic = {
			"type": "data",
			"bom-ref": f"{model_ref}:training:synthetic",
			"name": f"Synthetic training data of {model['name']}",
			"description": "Training data generated by the teacher models this component depends on.",
			"data": [
				{
					"type": "dataset",
					"name": f"Synthetic training data of {model['name']}",
					"description": entry.get("teachers_note") or "Generated by the listed teacher models.",
				}
			],
		}
		data_components.append(synthetic)

	model["modelCard"] = {
		"bom-ref": f"{model_ref}:card",
		"modelParameters": {
			"datasets": [{"ref": c["bom-ref"]} for c in data_components],
			"inputs": [{"format": "text"}],
			"outputs": [{"format": "text"}],
		},
		"quantitativeAnalysis": {"performanceMetrics": copy.deepcopy(run["metrics"])},
	}
	if run["kind"] == "foames-bench":
		model["modelCard"]["modelParameters"]["task"] = "code generation in an agent harness"

	# The rest of the run.
	components = [model, *data_components, *teacher_components]
	run_depends = [model_ref]
	harnesses = registry.get("harnesses") or {}
	harness_info = harnesses.get(run["harness"]) or {}
	harness = {
		"type": "application",
		"bom-ref": f"harness:{slug(run['harness'])}",
		"name": harness_info.get("name") or run["harness"],
		"description": "Agent harness or adapter that sent the task to the model.",
	}
	if run.get("harness_version"):
		harness["version"] = run["harness_version"]
	supplier = org_entity(registry, harness_info.get("supplier"))
	if supplier:
		supplier["bom-ref"] = f"{harness['bom-ref']}:supplier"
		harness["supplier"] = supplier
	if license_entry(harness_info.get("license")):
		harness["licenses"] = license_entry(harness_info.get("license"))
	if harness_info.get("purl") and run.get("harness_version"):
		harness["purl"] = f"{harness_info['purl']}@{run['harness_version']}"
	if harness_info.get("url"):
		harness["externalReferences"] = [{"type": "vcs", "url": harness_info["url"]}]
	components.append(harness)
	run_depends.append(harness["bom-ref"])

	service = None
	key = service_key(run)
	service_info = (registry.get("services") or {}).get(key or "")
	if service_info and service_info.get("hosting") != "self":
		provider = org_entity(registry, service_info.get("provider"))
		service = {
			"bom-ref": f"service:{key}",
			"name": service_info["name"],
			"description": service_info.get("description", ""),
			"trustZone": "external inference provider",
			"properties": [
				prop("service.hosting", service_info.get("hosting")),
				prop("service.location", service_info.get("location") or "unknown"),
			],
		}
		if provider:
			provider["bom-ref"] = f"{service['bom-ref']}:provider"
			service["provider"] = provider
		if service_info.get("endpoint"):
			service["endpoints"] = [service_info["endpoint"]]
		run_depends.append(service["bom-ref"])
	elif service_info:
		runtime_info = harnesses.get("ollama") or {}
		runtime = {
			"type": "application",
			"bom-ref": "runtime:ollama",
			"name": runtime_info.get("name", "ollama"),
			"description": service_info.get("description", "Local inference runtime."),
		}
		if run.get("runtime_version"):
			runtime["version"] = run["runtime_version"]
		if license_entry(runtime_info.get("license")):
			runtime["licenses"] = license_entry(runtime_info.get("license"))
		if runtime_info.get("url"):
			runtime["externalReferences"] = [{"type": "vcs", "url": runtime_info["url"]}]
		components.append(runtime)
		run_depends.append(runtime["bom-ref"])

	if run.get("sandbox_image_sha256"):
		components.append(
			{
				"type": "container",
				"bom-ref": "container:sandbox",
				"name": "foames-bench-agent",
				"description": f"Sandbox image the agent ran in ({run.get('sandbox')}).",
				"hashes": [{"alg": "SHA-256", "content": run["sandbox_image_sha256"]}],
			}
		)
		run_depends.append("container:sandbox")

	hardware = {
		"type": "device",
		"bom-ref": "hardware:runner",
		"name": "Benchmark runner",
		"description": run.get("environment") or "Not recorded.",
	}
	if run.get("platform"):
		hardware["properties"] = [prop("platform", run["platform"])]
	components.append(hardware)
	run_depends.append(hardware["bom-ref"])
	if service is not None:
		components.append(
			{
				"type": "device",
				"bom-ref": "hardware:inference",
				"name": "Inference hardware",
				"description": "The provider's serving hardware; the provider does not disclose it.",
			}
		)
		unknown.append("Infrastructure hardware (inference)")

	for i, item in enumerate(run["evaluation_data"]):
		component = {
			"type": "data",
			"bom-ref": f"evaluation:{i}",
			"name": item["name"],
			"data": [{"type": "dataset", "name": item["name"], "description": item["description"]}],
			"properties": [prop("evaluation.synthetic", str(bool(item.get("synthetic"))).lower())],
		}
		if item.get("split"):
			component["properties"].append(prop("evaluation.split", item["split"]))
		if item.get("items") is not None:
			component["properties"].append(prop("evaluation.items", item["items"]))
		if item.get("sha256"):
			component["hashes"] = [{"alg": "SHA-256", "content": str(item["sha256"]).removeprefix("sha256:")}]
		if license_entry(item.get("license")):
			component["licenses"] = license_entry(item.get("license"))
		if item.get("source_url"):
			component["externalReferences"] = [{"type": "distribution", "url": item["source_url"]}]
		components.append(component)
		run_depends.append(component["bom-ref"])

	if run.get("bench_version"):
		bench = {
			"type": "application",
			"bom-ref": "foames-bench",
			"name": "foames-bench",
			"version": run["bench_version"],
			"supplier": copy.deepcopy(SUPPLIER),
			"licenses": license_entry("Apache-2.0"),
		}
		if run.get("foames_commit"):
			bench["purl"] = f"pkg:github/clr-technologies-inc/foames@{run['foames_commit']}"
			bench["properties"] = [prop("source.dirty", str(bool(run.get("source_dirty"))).lower())]
		components.append(bench)
		run_depends.append("foames-bench")

	# Dependencies: the run uses everything; the model was trained on its data; synthetic data came
	# from the teachers (G7 "dataset dependency relationship").
	dependencies = [
		{"ref": RUN_REF, "dependsOn": sorted(set(run_depends))},
		{"ref": model_ref, "dependsOn": sorted(c["bom-ref"] for c in data_components)},
	]
	if synthetic is not None:
		dependencies.append(
			{"ref": synthetic["bom-ref"], "dependsOn": [t["bom-ref"] for t in teacher_components]}
		)

	unknown += g7_unknowns(model, data_components, entry)

	def pointers(predicate) -> list[str]:
		return [f"/components/{i}" for i, c in enumerate(components) if predicate(c)]

	registry_refs = {model_ref, *(c["bom-ref"] for c in data_components + teacher_components)}
	citations = [
		{
			"bom-ref": "citation:run",
			"pointers": ["/metadata/component", *pointers(lambda c: c["bom-ref"] not in registry_refs)],
			"attributedTo": TOOL_REF,
			"timestamp": timestamp,
			"note": "From the run's own files: manifest, results, model digest and tool versions.",
		},
		{
			"bom-ref": "citation:registry",
			"pointers": pointers(lambda c: c["bom-ref"] in registry_refs),
			"attributedTo": SUPPLIER_REF,
			"timestamp": timestamp,
			"note": (
				"Producer, license, lineage, teachers and training data as the model's publisher declares "
				f"them, curated in sbom/ai-models.json (checked {registry.get('checked')}, "
				f"verified: {str(bool(entry.get('verified'))).lower()}). The model's revision and scores "
				"come from the run."
			),
		},
	]
	if service is not None:
		citations.append(
			{
				"bom-ref": "citation:service",
				"pointers": ["/services"],
				"attributedTo": SUPPLIER_REF,
				"timestamp": timestamp,
				"note": "Inference service, curated in sbom/ai-models.json.",
			}
		)

	metadata_component = {
		"type": "application",
		"bom-ref": RUN_REF,
		"name": f"benchmark run {run['id']}",
		"description": f"{run['kind']} run of agent {run.get('agent')} on {len(run['tasks'])} task(s).",
		"properties": [
			prop("run.kind", run["kind"]),
			prop("run.agent", run.get("agent")),
			prop("run.tasks", " ".join(t for t in run["tasks"] if t)),
		],
	}
	if run.get("tier"):
		metadata_component["properties"].append(prop("run.tier", run["tier"]))
	metadata_properties = [prop("g7.unknown", element) for element in unknown]

	seed = "#".join([REPO_URL, run["kind"], run["id"], run["model"], str(revision.get("value"))])
	bom = {
		"$schema": build_sbom.SCHEMA_URL,
		"bomFormat": "CycloneDX",
		"specVersion": SPEC_VERSION,
		"serialNumber": f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, seed)}",
		"version": 1,
		"metadata": {
			"timestamp": timestamp,
			"lifecycles": [{"name": "evaluation", "description": "A benchmark run of an AI model."}],
			"tools": {
				"components": [
					{
						"type": "application",
						"bom-ref": TOOL_REF,
						"name": "foames-aibom-builder",
						"version": tool_version,
						"supplier": copy.deepcopy(SUPPLIER),
						"externalReferences": [
							{"type": "vcs", "url": f"{REPO_URL}/blob/main/sbom/build_aibom.py"}
						],
					}
				]
			},
			"supplier": {"bom-ref": SUPPLIER_REF, **copy.deepcopy(SUPPLIER)},
			"component": metadata_component,
			"distributionConstraints": {"tlp": "CLEAR"},
			"properties": metadata_properties,
		},
		"components": components,
		"dependencies": dependencies,
		"citations": citations,
	}
	if service is not None:
		bom["services"] = [service]
	if not metadata_properties:
		bom["metadata"].pop("properties")
	return bom


def g7_unknowns(model: dict, data_components: list[dict], entry: dict) -> list[str]:
	"""The G7 model and dataset elements this BOM cannot fill in."""
	coverage = g7_coverage_from_parts(model, data_components, entry)
	return [element for element, present in coverage.items() if not present]


def g7_coverage_from_parts(model: dict, data_components: list[dict], entry: dict) -> dict[str, bool]:
	props = {p["name"].removeprefix(PREFIX): p["value"] for p in model.get("properties") or []}
	disclosure = (entry.get("training_data") or {}).get("disclosure", "unknown")
	published = [c for c in data_components if c.get("externalReferences")]
	lineage_known = bool(entry.get("ancestors") or entry.get("teachers")) or disclosure == "full"
	coverage = {
		"Model name": bool(model.get("name")),
		"Model identifier": bool(props.get("model.id")),
		"Model version": bool(model.get("version")),
		# The G7 element is the model's latest update, which the date a run pulled or called it is not.
		"Model timestamp": bool(entry.get("released")),
		"Model producer": bool(model.get("manufacturer")),
		"Model description": lineage_known,
		"Model hash value": bool(model.get("hashes")),
		"Model hash algorithm": bool(model.get("hashes")),
		"Model properties": bool(entry.get("parameters")),
		"Model input-output properties": True,
		"Model training properties": bool(entry.get("training_properties")),
		"Model license": bool(model.get("licenses")),
		"Model external references": bool(model.get("externalReferences")),
		"Dataset name": bool(published) or disclosure in ("full", "partial"),
		"Dataset description": disclosure in ("full", "partial", "summary"),
		"Dataset content": disclosure in ("full", "partial", "summary"),
		"Dataset identifier": bool(published),
		"Dataset hash": any(c.get("hashes") for c in data_components),
		"Dataset provenance": disclosure in ("full", "partial"),
		"Dataset statistical properties": disclosure == "full",
		"Dataset sensitivity": False,
		"Dataset dependency relationship": bool(entry.get("teachers")),
		"Dataset license": any(c.get("licenses") for c in data_components),
	}
	return coverage


def coverage_of(bom: dict) -> dict[str, bool]:
	"""Which G7 model and dataset elements a built AI SBOM fills in."""
	missing = {
		p["value"] for p in (bom["metadata"].get("properties") or []) if p["name"] == PREFIX + "g7.unknown"
	}
	return {element: element not in missing for element in G7_MODEL_ELEMENTS + G7_DATASET_ELEMENTS}


def coverage_report(boms: list[tuple[str, dict]]) -> str:
	"""A Markdown table: one row per distinct model, G7 elements filled in, and the gaps."""
	rows = {}
	for _name, bom in boms:
		model = bom["components"][0]
		props = {p["name"].removeprefix(PREFIX): p["value"] for p in model.get("properties") or []}
		key = props.get("model.id")
		if key in rows:
			continue
		coverage = coverage_of(bom)
		model_hits = sum(coverage[e] for e in G7_MODEL_ELEMENTS)
		data_hits = sum(coverage[e] for e in G7_DATASET_ELEMENTS)
		rows[key] = (
			model["name"],
			(model.get("manufacturer") or {}).get("name", "unknown"),
			props.get("model.producer.country", "unknown"),
			props.get("model.weights", "unknown"),
			props.get("training-data.disclosure", "unknown"),
			props.get("model.revision.certainty", "unknown"),
			f"{model_hits}/{len(G7_MODEL_ELEMENTS)}",
			f"{data_hits}/{len(G7_DATASET_ELEMENTS)}",
		)
	lines = [
		"| Model | Producer | Country | Weights | Training data | Revision | G7 model elements | G7 dataset elements |",
		"| --- | --- | --- | --- | --- | --- | --- | --- |",
	]
	for key in sorted(rows, key=lambda k: rows[k][0].lower()):
		lines.append("| " + " | ".join(rows[key]) + " |")
	return "\n".join(lines) + "\n"


def validate(bom: dict) -> None:
	build_sbom.validate(bom)


def is_ai_task_result(path: Path) -> bool:
	try:
		data = load_json(path)
	except (OSError, ValueError):
		return False
	return isinstance(data, dict) and str(data.get("format", "")).startswith(AI_TASKS_FORMAT)


def discover(paths: list[Path]) -> list[tuple[str, Path]]:
	"""(kind, path) for every run folder and result file under the given paths."""
	found = []
	for path in paths:
		if path.is_file() and is_ai_task_result(path):
			found.append(("foames-ai-tasks", path))
		elif (path / "manifest.json").exists() and (path / "results.jsonl").exists():
			found.append(("foames-bench", path))
		elif path.is_dir():
			for child in sorted(path.iterdir()):
				if (child / "manifest.json").exists() and (child / "results.jsonl").exists():
					found.append(("foames-bench", child))
			for result in sorted(path.rglob("result.json")):
				if is_ai_task_result(result):
					found.append(("foames-ai-tasks", result))
	return found


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
	parser.add_argument(
		"--runs",
		type=Path,
		nargs="+",
		required=True,
		help="run folders, folders of run folders, or foames-ai-tasks result.json files",
	)
	parser.add_argument("--registry", type=Path, default=HERE / "ai-models.json")
	parser.add_argument("--out-dir", type=Path, required=True)
	parser.add_argument("--coverage", type=Path, help="also write a Markdown table of G7 element coverage")
	parser.add_argument("--validate", action="store_true", help="validate each BOM against the 1.7 schema")
	parser.add_argument(
		"--strict", action="store_true", help="fail when a run's model is missing from the registry"
	)
	args = parser.parse_args(argv)

	registry = load_registry(args.registry)
	tool_version = build_sbom.read_app_version()
	runs = discover(args.runs)
	if not runs:
		raise SystemExit("no benchmark runs found")
	args.out_dir.mkdir(parents=True, exist_ok=True)
	boms, missing = [], set()
	skipped = 0
	records = []
	for kind, path in runs:
		found = read_bench_runs(path) if kind == "foames-bench" else [read_ai_task_result(path)]
		if not found:
			skipped += 1
		records.extend(found)
	for run in records:
		if run["model"] not in registry["_by_id"]:
			missing.add(run["model"])
		bom = build_aibom(run, registry, tool_version=tool_version)
		if args.validate:
			validate(bom)
		name = f"{slug(run['id'])}.aibom.cdx.json"
		(args.out_dir / name).write_text(json.dumps(bom, indent=2) + "\n", encoding="utf-8")  # NOSONAR
		boms.append((name, bom))
	if args.coverage:
		args.coverage.parent.mkdir(parents=True, exist_ok=True)
		args.coverage.write_text(coverage_report(boms), encoding="utf-8")  # NOSONAR
	print(f"wrote {len(boms)} AI SBOMs to {args.out_dir} (skipped {skipped} runs without a model)")
	if missing:
		print(
			"models missing from the registry: "
			+ ", ".join(sorted(missing))
			+ f" (add an entry for each to {args.registry.name}; a hosted agent may pick a new model id)",
			file=sys.stderr,
		)
		if args.strict:
			return 1
	return 0


if __name__ == "__main__":
	sys.exit(main())
