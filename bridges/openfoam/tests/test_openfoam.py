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

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from foames_openfoam import runner
from foames_openfoam.cases import BUILTIN_CASES
from foames_openfoam.lifecycle import (
	Run,
	RunStore,
	TransitionError,
	idempotency_key,
	new_run_id,
	transition,
)
from foames_openfoam.manifest import ManifestError, config_hash, validate_manifest
from foames_openfoam.runner import Cancelled, _run_command, request_cancel, residual_summary, stop_all
from foames_openfoam.service import (
	CancelError,
	CapacityError,
	Provider,
	bearer_token_matches,
	make_handler,
	validate_server_security,
)


class LifecycleTests(unittest.TestCase):
	def test_happy_path(self):
		self.assertEqual(transition("draft", "queued"), "queued")
		self.assertEqual(transition("queued", "running"), "running")
		self.assertEqual(transition("running", "succeeded"), "succeeded")

	def test_terminal_states_are_final(self):
		for terminal in ("succeeded", "failed", "cancelled", "timed_out"):
			with self.assertRaises(TransitionError):
				transition(terminal, "running")

	def test_illegal_skips_rejected(self):
		with self.assertRaises(TransitionError):
			transition("draft", "running")
		with self.assertRaises(TransitionError):
			transition("queued", "succeeded")
		with self.assertRaises(TransitionError):
			transition("running", "queued")

	def test_store_refuses_ids_that_leave_its_directory(self):
		with tempfile.TemporaryDirectory() as root:
			store = RunStore(os.path.join(root, "runs"))
			with open(os.path.join(root, "secret.json"), "w", encoding="utf-8") as f:
				json.dump({"run_id": "x", "case": "leak"}, f)
			self.assertIsNone(store.load("../secret"))
			self.assertIsNone(store.load("run-0123456789abcdef/../../secret"))
			run = Run(run_id=new_run_id(), case="pitzdaily", idempotency_key="k")
			store.save(run)
			self.assertEqual(store.load(run.run_id).case, "pitzdaily")

	def test_run_set_status_timestamps(self):
		run = Run(run_id=new_run_id(), case="pitzdaily", idempotency_key="k")
		run.set_status("running")
		self.assertIsNotNone(run.started_at)
		run.set_status("succeeded")
		self.assertIsNotNone(run.finished_at)
		with self.assertRaises(TransitionError):
			run.set_status("failed")

	def test_idempotency_key_stable_and_sensitive(self):
		manifest = {"case": "pitzdaily", "params": {"end_time": 100.0}}
		first, again = idempotency_key(manifest, "eng"), idempotency_key(dict(manifest), "eng")
		self.assertEqual(first, again)
		self.assertNotEqual(idempotency_key(manifest, "eng"), idempotency_key(manifest, "qa"))
		self.assertNotEqual(
			idempotency_key(manifest), idempotency_key({"case": "pitzdaily", "params": {"end_time": 200.0}})
		)


class ManifestTests(unittest.TestCase):
	def test_valid_manifest_normalised(self):
		clean = validate_manifest(
			{"case": "pitzdaily", "params": {"end_time": 100}}, known_cases=tuple(BUILTIN_CASES)
		)
		self.assertEqual(clean["params"]["end_time"], 100.0)

	def test_unknown_case_rejected(self):
		with self.assertRaises(ManifestError):
			validate_manifest({"case": "my_solver"}, known_cases=tuple(BUILTIN_CASES))

	def test_unsafe_names_rejected(self):
		for bad in ("../etc", "PitzDaily", "a b", ""):
			with self.assertRaises(ManifestError):
				validate_manifest({"case": bad})

	def test_non_numeric_and_extra_params_rejected(self):
		with self.assertRaises(ManifestError):
			validate_manifest({"case": "pitzdaily", "params": {"end_time": "soon"}})
		with self.assertRaises(ManifestError):
			validate_manifest({"case": "pitzdaily", "params": {f"p{i}": i for i in range(40)}})

	def test_config_hash_covers_solver_version(self):
		manifest = validate_manifest({"case": "pitzdaily"}, known_cases=tuple(BUILTIN_CASES))
		self.assertNotEqual(config_hash(manifest, "2606"), config_hash(manifest, "2607"))


class RunStoreTests(unittest.TestCase):
	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.addCleanup(self.tmp.cleanup)
		self.store = RunStore(self.tmp.name)

	def test_submit_idempotency_via_store(self):
		manifest = {"case": "pitzdaily", "params": {}}
		key = idempotency_key(manifest, "eng")
		run = Run(run_id=new_run_id(), case="pitzdaily", idempotency_key=key)
		self.store.save(run)
		found = self.store.find_by_key(key)
		self.assertIsNotNone(found)
		self.assertEqual(found.run_id, run.run_id)
		self.assertIsNone(self.store.find_by_key("other"))

	def test_load_missing_returns_none(self):
		self.assertIsNone(self.store.load("run-nope"))

	def test_delete_accepts_only_run_ids(self):
		run = Run(run_id=new_run_id(), case="pitzdaily", idempotency_key="k")
		self.store.save(run)
		self.assertTrue(self.store.delete(run.run_id))
		self.assertFalse(self.store.delete(run.run_id))
		self.assertFalse(self.store.delete("../outside"))


class ProviderSecurityTests(unittest.TestCase):
	def test_bearer_auth_fails_closed_and_accepts_the_configured_token(self):
		self.assertFalse(bearer_token_matches("", ""))
		self.assertFalse(bearer_token_matches("secret", "Bearer wrong"))
		self.assertTrue(bearer_token_matches("secret", "Bearer secret"))

	def test_tokenless_service_requires_explicit_loopback_mode(self):
		with tempfile.TemporaryDirectory() as root:
			provider = Provider(root, root, token="")
			with self.assertRaises(ValueError):
				validate_server_security(provider, "127.0.0.1")
			self.assertTrue(validate_server_security(provider, "127.0.0.1", True))
			with self.assertRaises(ValueError):
				validate_server_security(provider, "0.0.0.0", True)

	def test_token_allows_non_loopback_bind(self):
		with tempfile.TemporaryDirectory() as root:
			provider = Provider(root, root, token="secret")
			self.assertFalse(validate_server_security(provider, "0.0.0.0"))


class ProviderCapacityTests(unittest.TestCase):
	def test_requester_variation_cannot_bypass_global_queue_limit(self):
		with tempfile.TemporaryDirectory() as root:
			provider = Provider(
				root,
				root,
				max_active_runs=1,
				max_queued_runs=1,
				max_run_bytes=1024,
				max_storage_bytes=4096,
			)
			gate = threading.Event()
			provider._execute = lambda run_id: gate.wait()
			manifest = {"case": "pitzdaily", "params": {}}
			try:
				first, created = provider.submit(manifest, requester="engineer")
				self.assertTrue(created)
				again, created = provider.submit(manifest, requester="engineer")
				self.assertFalse(created)
				self.assertEqual(again.run_id, first.run_id)
				provider.submit(manifest, requester="quality")
				with self.assertRaises(CapacityError):
					provider.submit(manifest, requester="attacker-controlled")
			finally:
				gate.set()
				provider._run_queue.join()

	def test_storage_reservation_rejects_a_run_over_global_budget(self):
		with tempfile.TemporaryDirectory() as root:
			provider = Provider(
				root,
				root,
				max_active_runs=1,
				max_queued_runs=0,
				max_run_bytes=8,
				max_storage_bytes=8,
			)
			os.makedirs(os.path.join(root, "work"), exist_ok=True)
			with open(os.path.join(root, "work", "retained.log"), "wb") as f:
				f.write(b"x")
			with self.assertRaises(CapacityError):
				provider.submit({"case": "pitzdaily", "params": {}}, requester="engineer")


class ProviderWorkDirTests(unittest.TestCase):
	def test_work_dir_comes_from_the_run_id_not_the_record(self):
		from foames_openfoam.runner import RunnerError

		with tempfile.TemporaryDirectory() as root:
			provider = Provider(root, root)
			run = Run(run_id=new_run_id(), case="pitzdaily", idempotency_key="k", work_dir="/etc")
			self.assertEqual(provider.work_dir(run), os.path.join(os.path.realpath(root), "work", run.run_id))
			run.run_id = "../escape"
			with self.assertRaises(RunnerError):
				provider.work_dir(run)

	@unittest.skipIf(os.name == "nt", "POSIX symlinks")
	def test_same_name_redirect_inside_the_work_root_is_refused(self):
		from foames_openfoam.runner import RunnerError

		with tempfile.TemporaryDirectory() as root:
			provider = Provider(root, root)
			run = Run(run_id=new_run_id(), case="pitzdaily", idempotency_key="k", work_dir="")
			elsewhere = os.path.join(root, "work", "other", run.run_id)
			os.makedirs(elsewhere)
			os.symlink(elsewhere, os.path.join(root, "work", run.run_id))
			with self.assertRaises(RunnerError):
				provider.work_dir(run)
			self.assertEqual(provider.artifact_names(run), [])
			self.assertIsNone(provider.artifact_path(run, "00-blockMesh.log"))

	@staticmethod
	def _running(provider: Provider) -> Run:
		run = Run(run_id=new_run_id(), case="pitzdaily", idempotency_key="k", work_dir="")
		run.set_status("running")
		provider.store.save(run)
		return run

	def test_cancel_that_cannot_be_recorded_is_reported(self):
		with tempfile.TemporaryDirectory() as root:
			provider = Provider(root, root)
			run = self._running(provider)
			with (
				mock.patch(
					"foames_openfoam.service.request_cancel", side_effect=PermissionError("read-only")
				),
				self.assertRaises(CancelError),
			):
				provider.cancel(run.run_id)
			self.assertEqual(provider.store.load(run.run_id).status, "running")
			provider.cancel(run.run_id)
			self.assertTrue(os.path.lexists(os.path.join(provider.work_dir(run), "CANCEL")))

	def test_cancel_counts_once_the_flag_exists(self):
		with tempfile.TemporaryDirectory() as root:
			provider = Provider(root, root)
			run = self._running(provider)
			directory = provider.work_dir(run)

			def flag_then_fail(work_dir):
				os.makedirs(work_dir, exist_ok=True)
				with open(os.path.join(work_dir, "CANCEL"), "w", encoding="utf-8") as target:
					target.write("cancel")
				raise OSError("close failed")

			with mock.patch("foames_openfoam.service.request_cancel", side_effect=flag_then_fail):
				self.assertEqual(provider.cancel(run.run_id).status, "running")
			self.assertTrue(os.path.lexists(os.path.join(directory, "CANCEL")))

	def test_http_cancel_failure_returns_an_error(self):
		import http.client
		from http.server import ThreadingHTTPServer

		with tempfile.TemporaryDirectory() as root:
			provider = Provider(root, root)
			provider._allow_unauthenticated = True
			run = self._running(provider)
			server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(provider))
			thread = threading.Thread(target=server.serve_forever, daemon=True)
			thread.start()
			try:
				with mock.patch(
					"foames_openfoam.service.request_cancel", side_effect=PermissionError("read-only")
				):
					connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
					connection.request("POST", f"/runs/{run.run_id}/cancel")
					response = connection.getresponse()
					body = json.load(response)
					connection.close()
			finally:
				server.shutdown()
				server.server_close()
			self.assertEqual(response.status, 500)
			self.assertFalse(body["ok"])
			self.assertNotIn(root, body["error"])

	@staticmethod
	def _with_log(provider: Provider, text: str = "log") -> tuple:
		run = ProviderWorkDirTests._running(provider)
		directory = os.path.join(provider.work_root, "work", run.run_id)
		os.makedirs(directory)
		with open(os.path.join(directory, "00-blockMesh.log"), "w") as f:
			f.write(text)
		return run, directory

	def test_running_log_is_served_from_the_run_directory(self):
		with tempfile.TemporaryDirectory() as root:
			provider = Provider(root, root)
			run, _ = self._with_log(provider, "mesh ok")
			artifact = provider.open_artifact(run, "00-blockMesh.log")
			self.assertIsNotNone(artifact)
			with artifact:
				self.assertEqual(artifact.read(), b"mesh ok")

	@unittest.skipIf(os.name == "nt", "POSIX symlinks")
	def test_link_planted_under_an_artifact_name_is_not_served(self):
		import http.client
		from http.server import ThreadingHTTPServer

		with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as outside:
			provider = Provider(root, root)
			provider._allow_unauthenticated = True
			run, directory = self._with_log(provider)
			secret = os.path.join(outside, "secret.txt")
			with open(secret, "w") as f:
				f.write("outside")
			os.symlink(secret, os.path.join(directory, "01-simpleFoam.log"))
			run.result = {"artifacts": ["00-blockMesh.log", "01-simpleFoam.log"]}
			self.assertEqual(provider.artifact_names(run), ["00-blockMesh.log"])
			self.assertIsNone(provider.artifact_path(run, "01-simpleFoam.log"))
			self.assertIsNone(provider.open_artifact(run, "01-simpleFoam.log"))
			server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(provider))
			thread = threading.Thread(target=server.serve_forever, daemon=True)
			thread.start()
			try:
				connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
				connection.request("GET", f"/runs/{run.run_id}/artifacts/01-simpleFoam.log")
				response = connection.getresponse()
				body = response.read()
				connection.close()
			finally:
				server.shutdown()
				server.server_close()
			self.assertEqual(response.status, 404)
			self.assertNotIn(b"outside", body)

	def test_artifact_swapped_after_the_check_is_refused(self):
		from foames_openfoam import service

		with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as outside:
			provider = Provider(root, root)
			run, _ = self._with_log(provider)
			other = os.path.join(outside, "other.log")
			with open(other, "w") as f:
				f.write("other")
			checked = os.lstat(other)
			with mock.patch.object(service, "_regular_entry", return_value=checked):
				self.assertIsNone(provider.open_artifact(run, "00-blockMesh.log"))

	def test_artifact_without_a_file_identity_is_refused(self):
		from foames_openfoam import service

		with tempfile.TemporaryDirectory() as root:
			provider = Provider(root, root)
			run, directory = self._with_log(provider)
			real = os.lstat(os.path.join(directory, "00-blockMesh.log"))
			anonymous = os.stat_result((real.st_mode, 0, 0, 1, 0, 0, real.st_size, 0, 0, 0))
			with mock.patch.object(service, "_regular_entry", return_value=anonymous):
				self.assertIsNone(provider.open_artifact(run, "00-blockMesh.log"))

	def test_hard_link_to_a_file_elsewhere_is_not_served(self):
		with tempfile.TemporaryDirectory() as root:
			provider = Provider(root, root)
			run, directory = self._with_log(provider)
			secret = os.path.join(root, "secret.txt")
			with open(secret, "w") as f:
				f.write("outside")
			try:
				os.link(secret, os.path.join(directory, "01-simpleFoam.log"))
			except OSError as e:
				self.skipTest(f"hard links unavailable: {e}")
			self.assertIsNone(provider.open_artifact(run, "01-simpleFoam.log"))

	def test_malformed_artifact_names_are_not_found(self):
		with tempfile.TemporaryDirectory() as root:
			provider = Provider(root, root)
			run, _ = self._with_log(provider)
			self.assertIsNone(provider.artifact_path(run, "00-blockMesh.log\x00"))
			self.assertIsNone(provider.open_artifact(run, "00-blockMesh.log\x00"))
			self.assertIsNone(provider.artifact_path(run, "\udcff.log"))

	@unittest.skipIf(os.name == "nt", "POSIX symlinks")
	def test_pruning_removes_a_planted_link_and_keeps_its_target(self):
		with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as outside:
			provider = Provider(root, root)
			provider.max_retained_runs = 0
			run = Run(run_id=new_run_id(), case="pitzdaily", idempotency_key="k", work_dir="")
			run.set_status("cancelled")
			provider.store.save(run)
			kept = os.path.join(outside, "keep.txt")
			with open(kept, "w") as f:
				f.write("keep")
			os.makedirs(os.path.join(root, "work"), exist_ok=True)
			link = os.path.join(root, "work", run.run_id)
			os.symlink(outside, link)
			provider._prune_retained()
			self.assertFalse(os.path.lexists(link))
			self.assertTrue(os.path.exists(kept))
			self.assertIsNone(provider.store.load(run.run_id))

	@unittest.skipIf(os.name == "nt", "POSIX symlinks")
	def test_symlinked_run_directory_is_refused(self):
		from foames_openfoam.runner import RunnerError

		with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as outside:
			provider = Provider(root, root)
			run = Run(run_id=new_run_id(), case="pitzdaily", idempotency_key="k", work_dir="")
			os.makedirs(os.path.join(root, "work"))
			os.symlink(outside, os.path.join(root, "work", run.run_id))
			with self.assertRaises(RunnerError):
				provider.work_dir(run)


class ResidualTests(unittest.TestCase):
	def test_extracts_final_residuals_per_field(self):
		log = (
			"Solving for p, Initial residual = 0.5, Final residual = 0.01, No Iterations 5\n"
			"Solving for Ux, Initial residual = 0.4, Final residual = 0.02, No Iterations 3\n"
			"Solving for p, Initial residual = 0.01, Final residual = 0.001, No Iterations 2\n"
		)
		# The regex pairs 'Solving for X' with a following 'Final residual' line.
		summary = residual_summary(log)
		self.assertIn("p", summary)
		self.assertEqual(summary["p"], 0.001)

	def test_empty_log(self):
		self.assertEqual(residual_summary("nothing here"), {})


# A stand-in solver: starts a child (as mpirun starts ranks), records both pids, then runs on.
SOLVER = """
import os, subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
with open(sys.argv[1], "w") as f:
    f.write(f"{os.getpid()} {child.pid}")
time.sleep(120)
"""


def _alive(pid: int) -> bool:
	try:
		os.kill(pid, 0)
	except ProcessLookupError:
		return False
	except PermissionError:
		return True
	# A killed child stays a zombie until its parent reaps it; a zombie is not running.
	try:
		with open(f"/proc/{pid}/stat") as f:
			return f.read().split(")")[-1].split()[0] != "Z"
	except OSError:
		return True


@unittest.skipIf(os.name == "nt", "POSIX process groups")
class CancellationTests(unittest.TestCase):
	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.addCleanup(self.tmp.cleanup)
		self.work = self.tmp.name
		self.pids = os.path.join(self.work, "pids")
		self.cmd = [sys.executable, "-c", SOLVER, self.pids]

	def _wait_for_pids(self):
		deadline = time.monotonic() + 20
		while time.monotonic() < deadline:
			if os.path.exists(self.pids):
				with open(self.pids) as f:
					text = f.read().split()
				if len(text) == 2:
					return [int(p) for p in text]
			time.sleep(0.05)
		self.fail("the stand-in solver did not start")

	def _run(self, timeout=60.0):
		return _run_command(
			self.cmd,
			self.work,
			os.path.join(self.work, "solver.log"),
			timeout,
			self.work,
			poll=0.05,
			grace=2.0,
		)

	def test_cancel_stops_the_running_solver_and_its_children(self):
		def cancel_when_started():
			self.started = self._wait_for_pids()
			request_cancel(self.work)

		thread = threading.Thread(target=cancel_when_started)
		thread.start()
		began = time.monotonic()
		with self.assertRaises(Cancelled):
			self._run()
		thread.join()
		self.assertLess(time.monotonic() - began, 30)
		time.sleep(0.2)
		for pid in self.started:
			self.assertFalse(_alive(pid), f"process {pid} still running after cancel")

	def test_timeout_stops_the_solver_group(self):
		code, seconds = self._run(timeout=1.5)
		self.assertEqual(code, "timeout")
		self.assertLess(seconds, 30)
		time.sleep(0.2)
		for pid in self._wait_for_pids():
			self.assertFalse(_alive(pid))

	def test_stop_all_stops_running_solvers_on_shutdown(self):
		results = []
		thread = threading.Thread(target=lambda: results.append(self._run()))
		thread.start()
		started = self._wait_for_pids()
		stop_all(grace=2.0)
		thread.join(timeout=30)
		self.assertFalse(thread.is_alive())
		time.sleep(0.2)
		for pid in started:
			self.assertFalse(_alive(pid), f"process {pid} still running after shutdown")

	def test_cancel_before_start_runs_nothing(self):
		request_cancel(self.work)
		with self.assertRaises(Cancelled):
			self._run()
		self.assertFalse(os.path.exists(self.pids))


class RunDirectoryJunctionTests(unittest.TestCase):
	"""Windows reports a directory junction as a reparse point, never through os.path.islink."""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.addCleanup(self.tmp.cleanup)
		self.target = os.path.join(self.tmp.name, "target")
		os.mkdir(self.target)

	def test_reparse_point_run_directory_is_refused(self):
		from foames_openfoam.runner import RunnerError, _confined_work_dir

		real_lstat = os.lstat
		junction = os.path.join(self.tmp.name, "junction")
		os.mkdir(junction)

		def lstat(path, *args, **kwargs):
			info = real_lstat(path, *args, **kwargs)
			if os.path.normcase(os.fspath(path)) != os.path.normcase(os.path.abspath(junction)):
				return info
			return mock.Mock(st_mode=info.st_mode, st_file_attributes=runner._REPARSE_POINT)

		with mock.patch.object(runner.os, "lstat", side_effect=lstat), self.assertRaises(RunnerError):
			_confined_work_dir(junction)
		self.assertEqual(_confined_work_dir(self.target), os.path.realpath(self.target))

	@unittest.skipUnless(os.name == "nt", "Windows directory junctions")
	def test_windows_junction_run_directory_is_refused(self):
		import _winapi

		from foames_openfoam.runner import RunnerError

		junction = os.path.join(self.tmp.name, "junction")
		_winapi.CreateJunction(self.target, junction)
		self.addCleanup(os.rmdir, junction)
		with self.assertRaises(RunnerError):
			request_cancel(junction)
		self.assertFalse(os.path.lexists(os.path.join(self.target, "CANCEL")))


@unittest.skipIf(os.name == "nt", "POSIX symlinks")
class RunnerPathTests(unittest.TestCase):
	"""A case's own commands can plant links in the run directory; the runner never follows them."""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.addCleanup(self.tmp.cleanup)
		self.work = os.path.join(self.tmp.name, "run")
		os.mkdir(self.work)
		self.victim = os.path.join(self.tmp.name, "victim.txt")
		with open(self.victim, "w") as f:
			f.write("untouched")

	def _victim(self):
		with open(self.victim) as f:
			return f.read()

	def test_cancel_never_writes_through_a_planted_link(self):
		os.symlink(self.victim, os.path.join(self.work, "CANCEL"))
		request_cancel(self.work)
		self.assertEqual(self._victim(), "untouched")
		with self.assertRaises(Cancelled):
			_run_command(
				[sys.executable, "-c", "pass"], self.work, os.path.join(self.work, "a.log"), 5, self.work
			)

	def test_write_replaces_a_dangling_link_without_creating_its_target(self):
		path = os.path.join(self.work, "CANCEL")
		missing = os.path.join(self.tmp.name, "created-through-link.txt")
		os.symlink(missing, path)
		with runner._open_for_write(path) as target:
			target.write("cancel")
		self.assertFalse(os.path.lexists(missing))
		self.assertFalse(os.path.islink(path))
		with open(path) as f:
			self.assertEqual(f.read(), "cancel")

	def test_write_gives_up_when_an_entry_keeps_reappearing(self):
		path = os.path.join(self.work, "00-blockMesh.log")
		with (
			mock.patch.object(runner.os, "open", side_effect=FileExistsError(path)),
			self.assertRaises(runner.RunnerError),
		):
			runner._create_fresh(path)
		self.assertEqual(self._victim(), "untouched")

	def _leftovers(self):
		return [n for n in os.listdir(self.work) if n.startswith(".write-")]

	def test_windows_write_publishes_after_the_handle_closes(self):
		path = os.path.join(self.work, "00-blockMesh.log")
		missing = os.path.join(self.tmp.name, "created-through-link.txt")
		os.symlink(missing, path)
		with mock.patch.object(runner, "_EXCLUSIVE_CREATE_REFUSES_LINKS", False):
			with runner._open_for_write(path) as target:
				self.assertTrue(os.path.islink(path))
				target.write("log")
			with self.assertRaises(RuntimeError), runner._open_for_write(path) as target:
				target.write("partial")
				raise RuntimeError("command failed")
		self.assertFalse(os.path.lexists(missing))
		self.assertFalse(os.path.islink(path))
		with open(path) as f:
			self.assertEqual(f.read(), "partial")
		self.assertEqual(self._leftovers(), [])

	def test_windows_write_waits_for_inherited_handles_to_close(self):
		path = os.path.join(self.work, "CANCEL")
		real_replace = os.replace
		calls = []

		def held_twice(source, destination):
			calls.append(source)
			if len(calls) <= 2:
				raise PermissionError("in use")
			real_replace(source, destination)

		with (
			mock.patch.object(runner, "_EXCLUSIVE_CREATE_REFUSES_LINKS", False),
			mock.patch.object(runner, "_PUBLISH_DELAY_SECONDS", 0),
			mock.patch.object(runner.os, "replace", side_effect=held_twice),
			runner._open_for_write(path) as target,
		):
			target.write("cancel")
		self.assertEqual(len(calls), 3)
		with open(path) as f:
			self.assertEqual(f.read(), "cancel")

	def test_windows_write_reports_a_handle_that_stays_open(self):
		path = os.path.join(self.work, "00-blockMesh.log")
		with (
			mock.patch.object(runner, "_EXCLUSIVE_CREATE_REFUSES_LINKS", False),
			mock.patch.object(runner, "_PUBLISH_DELAY_SECONDS", 0),
			mock.patch.object(runner.os, "replace", side_effect=PermissionError("in use")),
			self.assertRaises(runner.RunnerError),
			runner._open_for_write(path) as target,
		):
			target.write("log")
		self.assertEqual(len(self._leftovers()), 1)

	def test_cancel_and_command_log_work_with_the_windows_writer(self):
		log = os.path.join(self.work, "00-blockMesh.log")
		with mock.patch.object(runner, "_EXCLUSIVE_CREATE_REFUSES_LINKS", False):
			code, _ = _run_command([sys.executable, "-c", "print('x')"], self.work, log, 5, self.work)
			self.assertEqual(code, 0)
			request_cancel(self.work)
		with open(log) as f:
			self.assertEqual(f.read().strip(), "x")
		self.assertTrue(os.path.isfile(os.path.join(self.work, "CANCEL")))
		self.assertEqual(self._leftovers(), [])

	def test_command_log_replaces_a_planted_link_instead_of_following_it(self):
		log = os.path.join(self.work, "00-blockMesh.log")
		os.symlink(self.victim, log)
		code, _ = _run_command([sys.executable, "-c", "print('x')"], self.work, log, 5, self.work)
		self.assertEqual(code, 0)
		self.assertEqual(self._victim(), "untouched")
		self.assertFalse(os.path.islink(log))
		with open(log) as f:
			self.assertEqual(f.read().strip(), "x")

	def test_command_log_must_sit_in_the_run_directory(self):
		from foames_openfoam.runner import RunnerError

		with self.assertRaises(RunnerError):
			_run_command([sys.executable, "-c", "pass"], self.work, self.victim, 5, self.work)
		self.assertEqual(self._victim(), "untouched")

	def test_symlinked_run_directory_is_refused(self):
		from foames_openfoam.runner import RunnerError

		link = os.path.join(self.tmp.name, "linked-run")
		os.symlink(self.work, link)
		with self.assertRaises(RunnerError):
			request_cancel(link)
		self.assertFalse(os.path.lexists(os.path.join(self.work, "CANCEL")))

	def test_storage_size_ignores_linked_files_outside_the_run(self):
		from foames_openfoam.runner import _work_size

		big = os.path.join(self.tmp.name, "big.bin")
		with open(big, "wb") as f:
			f.write(b"x" * 4096)
		os.symlink(big, os.path.join(self.work, "big-link"))
		os.symlink(self.tmp.name, os.path.join(self.work, "dir-link"))
		with open(os.path.join(self.work, "own.bin"), "wb") as f:
			f.write(b"y" * 10)
		self.assertEqual(_work_size(self.work), 10)


class WindowsStopTests(unittest.TestCase):
	@staticmethod
	def test_force_stop_kills_the_process_on_windows():
		proc = mock.Mock()
		with mock.patch.object(runner.os, "name", "nt"):
			runner._signal_group(proc, force=True)
		proc.kill.assert_called_once_with()
		proc.send_signal.assert_not_called()


if __name__ == "__main__":
	unittest.main()
