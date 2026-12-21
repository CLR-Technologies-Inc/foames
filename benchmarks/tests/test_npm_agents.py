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

"""Exercise locked sandbox installation with npm replaced by a local command recorder."""

import base64
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

INSTALLER = Path(__file__).resolve().parents[1] / "sandbox/install-npm-agents.sh"
SANDBOX = INSTALLER.parent
DOCKERFILE = SANDBOX / "Dockerfile"
INTEGRITY = "sha512-" + base64.b64encode(bytes(64)).decode("ascii")
MOCK_NPM = """#!/usr/bin/env python3
import json, os, sys
with open(os.environ["NPM_LOG"], "a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
if os.environ.get("NPM_FAIL") == sys.argv[1]:
    sys.exit(9)
"""


@unittest.skipUnless(os.name != "nt" and shutil.which("sh"), "needs a POSIX shell")
class NpmAgentTests(unittest.TestCase):
	@staticmethod
	def graph(version="1.2.3", resolved="https://registry.npmjs.org/example/-/example-1.2.3.tgz"):
		manifest = {
			"name": "fixture-agents",
			"version": "1.0.0",
			"private": True,
			"dependencies": {"example": version},
		}
		lock = {
			"name": "fixture-agents",
			"version": "1.0.0",
			"lockfileVersion": 3,
			"requires": True,
			"packages": {
				"": {
					"name": "fixture-agents",
					"version": "1.0.0",
					"dependencies": {"example": version},
				},
				"node_modules/example": {
					"version": version,
					"resolved": resolved,
					"integrity": INTEGRITY,
				},
			},
		}
		return manifest, lock

	@staticmethod
	def install(manifest, lock, fail="", prepare=None, timeout=None):
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			(root / "package.json").write_text(json.dumps(manifest), encoding="utf-8")
			(root / "package-lock.json").write_text(json.dumps(lock), encoding="utf-8")
			if prepare is not None:
				prepare(root)
			mock = root / "npm"
			mock.write_text(MOCK_NPM)
			mock.chmod(0o755)
			log = root / "npm.jsonl"
			result = subprocess.run(
				["sh", str(INSTALLER), str(root)],
				env={
					**os.environ,
					"PATH": str(root) + os.pathsep + os.environ["PATH"],
					"NPM_LOG": str(log),
					"NPM_FAIL": fail,
				},
				capture_output=True,
				check=False,
				timeout=timeout,
			)
			calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
			return result.returncode, calls

	def test_exact_integrity_locked_graph_uses_npm_ci_then_unprivileged_rebuild(self):
		code, calls = self.install(*self.graph())
		self.assertEqual(code, 0)
		self.assertEqual(calls[0], ["ci", "--ignore-scripts", "--omit=dev", "--no-audit", "--no-fund"])
		self.assertEqual(calls[1], ["rebuild", "--omit=dev"])
		self.assertEqual(calls[-1], ["cache", "clean", "--force"])

	def test_tags_ranges_urls_and_unversioned_direct_dependencies_are_refused(self):
		for version in ("latest", "^1.2.3", "1.2", "https://example.test/agent.tgz"):
			with self.subTest(version=version):
				code, calls = self.install(*self.graph(version=version))
				self.assertNotEqual(code, 0)
				self.assertEqual(calls, [])

	def test_missing_integrity_insecure_resolution_and_links_are_refused(self):
		manifest, lock = self.graph()
		unsafe = []
		missing_integrity = json.loads(json.dumps(lock))
		del missing_integrity["packages"]["node_modules/example"]["integrity"]
		unsafe.append(missing_integrity)
		_, insecure_resolution = self.graph(resolved="http://registry.example.test/example.tgz")
		unsafe.append(insecure_resolution)
		link = json.loads(json.dumps(lock))
		link["packages"]["node_modules/example"] = {"version": "1.2.3", "link": True}
		unsafe.append(link)
		for candidate in unsafe:
			with self.subTest(candidate=candidate):
				code, calls = self.install(manifest, candidate)
				self.assertNotEqual(code, 0)
				self.assertEqual(calls, [])

	def test_committed_default_graph_is_exact_and_integrity_locked(self):
		manifest = json.loads((SANDBOX / "npm-agents.json").read_text(encoding="utf-8"))
		lock = json.loads((SANDBOX / "npm-agents-lock.json").read_text(encoding="utf-8"))
		code, calls = self.install(manifest, lock)
		self.assertEqual(code, 0)
		self.assertEqual(calls[0][0], "ci")

	def test_install_failure_prevents_rebuild(self):
		code, calls = self.install(*self.graph(), fail="ci")
		self.assertNotEqual(code, 0)
		self.assertEqual(len(calls), 1)

	def test_native_rebuild_failure_fails_the_image_build(self):
		code, calls = self.install(*self.graph(), fail="rebuild")
		self.assertNotEqual(code, 0)
		self.assertEqual(calls[-1], ["rebuild", "--omit=dev"])

	def test_symlinked_lock_inputs_are_refused_before_npm_runs(self):
		manifest, lock = self.graph()

		def swap_for_symlink(name):
			def prepare(root):
				outside = root / "outside"
				outside.mkdir()
				target = outside / name
				(root / name).replace(target)
				(root / name).symlink_to(target)

			return prepare

		for name in ("package.json", "package-lock.json"):
			with self.subTest(name=name):
				code, calls = self.install(manifest, lock, prepare=swap_for_symlink(name))
				self.assertNotEqual(code, 0)
				self.assertEqual(calls, [])

	def test_fifo_lock_inputs_are_refused_without_waiting_for_a_writer(self):
		manifest, lock = self.graph()

		def swap_for_fifo(name):
			def prepare(root):
				(root / name).unlink()
				os.mkfifo(root / name)

			return prepare

		for name in ("package.json", "package-lock.json"):
			with self.subTest(name=name):
				code, calls = self.install(manifest, lock, prepare=swap_for_fifo(name), timeout=60)
				self.assertNotEqual(code, 0)
				self.assertEqual(calls, [])

	def test_oversized_lock_is_refused_before_npm_runs(self):
		manifest, lock = self.graph()
		lock["padding"] = "x" * (16 * 1024 * 1024)
		code, calls = self.install(manifest, lock)
		self.assertNotEqual(code, 0)
		self.assertEqual(calls, [])

	def test_dockerfile_requires_a_base_digest_and_installs_agents_as_non_root(self):
		text = DOCKERFILE.read_text(encoding="utf-8")
		self.assertIn("FROM python:3.12-slim@${PYTHON_DIGEST}", text)
		self.assertLess(text.index("USER agent"), text.index("RUN sh /tmp/install-npm-agents.sh"))
		self.assertNotIn("npm install -g", text)


if __name__ == "__main__":
	unittest.main()
