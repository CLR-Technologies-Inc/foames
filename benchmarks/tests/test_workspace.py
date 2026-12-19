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

"""Real Git preparation and collection at worktree and Windows filesystem boundaries."""

import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from foames_bench import workspace
from foames_bench.paths import BENCH_ROOT


class TestWorkspace(unittest.TestCase):
	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.addCleanup(self.tmp.cleanup)
		self.root = Path(self.tmp.name).resolve()
		self.repo = self.root / "source"
		self.repo.mkdir()
		workspace._git(self.repo, "init", "-q", "-b", "main")
		(self.repo / "ordinary.txt").write_text("source", encoding="utf-8")
		(self.repo / ".gitignore").write_text(
			".env\nsite_config.json\n*.key\n.netrc\n*.secret\nsecrets/\n", encoding="utf-8"
		)
		self._commit_source("Source start")
		self.task = SimpleNamespace(module=lambda _name: None)

	def _commit_source(self, message="Source update"):
		workspace._git(self.repo, "add", "-A")
		workspace._git(self.repo, "commit", "-q", "-m", message)

	def test_sibling_worktrees_and_benchmark_answers_are_not_copied(self):
		for name in (".git", ".worktrees", "worktrees", "benchmarks"):
			folder = self.repo / name / "sibling"
			folder.mkdir(parents=True)
			(folder / "hidden-answer.txt").write_text("must stay outside", encoding="utf-8")
		ws = workspace.create(self.repo, self.root / "workspace", self.task)
		self.assertEqual((ws / "ordinary.txt").read_text(encoding="utf-8"), "source")
		for name in (".worktrees", "worktrees", "benchmarks"):
			self.assertFalse((ws / name).exists(), name)
		self.assertFalse((ws / ".git/sibling/hidden-answer.txt").exists())
		self.assertTrue((ws / ".foames-bench/stubs/frappe/__init__.py").is_file())
		self.assertEqual(workspace._git(ws, "tag").strip(), "task-start")

	def test_only_committed_head_enters_the_workspace(self):
		(self.repo / "ordinary.txt").write_text("dirty tracked value", encoding="utf-8")
		paths = (
			".env",
			"site_config.json",
			"host-private.key",
			".netrc",
			"account.secret",
			"secrets/provider-token",
			"untracked-notes.txt",
		)
		for name in paths:
			path = self.repo / name
			path.parent.mkdir(parents=True, exist_ok=True)
			path.write_text("must stay outside", encoding="utf-8")

		ws = workspace.create(self.repo, self.root / "workspace", self.task)

		self.assertEqual((ws / "ordinary.txt").read_text(encoding="utf-8"), "source")
		for name in paths:
			self.assertFalse((ws / name).exists(), name)

	def test_sensitive_file_committed_to_head_is_rejected(self):
		secret = self.repo / "committed.secret"
		secret.write_text("credential", encoding="utf-8")
		workspace._git(self.repo, "add", "-f", "--", secret.name)
		workspace._git(self.repo, "commit", "-q", "-m", "Add unsafe fixture")

		with self.assertRaisesRegex(SystemExit, "Refusing to expose sensitive material"):
			workspace.create(self.repo, self.root / "workspace", self.task)

	def test_private_key_content_with_an_ordinary_name_is_rejected(self):
		key = self.repo / "fixture.txt"
		key.write_text(
			"-----BEGIN PRIVATE KEY-----\nnot-a-real-key\n-----END PRIVATE KEY-----\n",
			encoding="utf-8",
		)
		self._commit_source("Add unsafe key fixture")

		with self.assertRaisesRegex(SystemExit, "Refusing to expose sensitive material"):
			workspace.create(self.repo, self.root / "workspace", self.task)

	def test_sensitive_task_setup_output_is_rejected(self):
		setup = SimpleNamespace(
			setup=lambda target: (target / ".env").write_text("TOKEN=secret\n", encoding="utf-8")
		)
		task = SimpleNamespace(module=lambda name: setup if name == "setup" else None)

		with self.assertRaisesRegex(SystemExit, "Refusing to expose sensitive material"):
			workspace.create(self.repo, self.root / "workspace", task)

	def test_stubs_also_come_from_their_committed_tree(self):
		stubs = self.repo / "benchmarks/foames_bench/stubs"
		(stubs / "frappe").mkdir(parents=True)
		(stubs / "frappe/__init__.py").write_text("# committed stub\n", encoding="utf-8")
		self._commit_source("Add benchmark stub")
		(stubs / "provider.secret").write_text("must stay outside", encoding="utf-8")

		with patch.object(workspace, "STUBS_DIR", stubs):
			ws = workspace.create(self.repo, self.root / "workspace", self.task)

		self.assertTrue((ws / ".foames-bench/stubs/frappe/__init__.py").is_file())
		self.assertFalse((ws / ".foames-bench/stubs/provider.secret").exists())

	def test_public_environment_example_and_task_setup_are_preserved(self):
		(self.repo / ".env.example").write_text("PUBLIC_SETTING=example\n", encoding="utf-8")
		self._commit_source("Add public environment example")

		def module(name):
			if name != "setup":
				return None
			return SimpleNamespace(
				setup=lambda target: (target / "task-fixture.txt").write_text("planted", encoding="utf-8")
			)

		ws = workspace.create(
			self.repo, self.root / "workspace", SimpleNamespace(module=module)
		)
		self.assertEqual((ws / ".env.example").read_text(encoding="utf-8"), "PUBLIC_SETTING=example\n")
		self.assertEqual((ws / "task-fixture.txt").read_text(encoding="utf-8"), "planted")

	def test_workspace_below_worktree_roots_does_not_copy_itself(self):
		for name in (".worktrees", "worktrees"):
			with self.subTest(root=name):
				ws = workspace.create(self.repo, self.repo / name / "evaluation", self.task)
				self.assertTrue((ws / "ordinary.txt").is_file())
				self.assertFalse((ws / name).exists())

	def test_reprepare_removes_read_only_git_objects(self):
		ws = workspace.create(self.repo, self.root / "workspace", self.task)
		marker = ws / ".git/objects/readonly-probe"
		marker.write_text("old workspace", encoding="utf-8")
		marker.chmod(stat.S_IRUSR)
		workspace.create(self.repo, ws, self.task)
		self.assertFalse(marker.exists())
		self.assertEqual(workspace._git(ws, "rev-list", "--count", "HEAD").strip(), "1")

	def test_prepare_and_collect_support_long_paths(self):
		relative = Path(*(["long-directory-" + "x" * 70] * 3)) / "reading.txt"
		original = self.repo / relative
		original.parent.mkdir(parents=True)
		original.write_text("baseline", encoding="utf-8")
		self._commit_source("Add long path")
		ws = workspace.create(self.repo, self.root / "workspace", self.task)
		self.assertEqual(workspace._git(ws, "config", "--get", "core.longpaths").strip(), "true")
		(ws / relative).write_text("changed", encoding="utf-8")
		change = workspace.collect(ws)
		self.assertEqual(change["changed"], [{"status": "M", "path": relative.as_posix()}])
		self.assertIn("+changed", change["patch"])

	def test_read_only_cleanup_does_not_change_a_symlink_target(self):
		error = PermissionError("cannot unlink the workspace entry")
		with (
			patch.object(workspace.os, "lstat", return_value=SimpleNamespace(st_mode=stat.S_IFLNK)),
			patch.object(workspace.os, "chmod") as chmod,
			self.assertRaises(PermissionError) as raised,
		):
			workspace._remove_readonly(os.unlink, self.root / "link", (PermissionError, error, None))
		self.assertIs(raised.exception, error)
		chmod.assert_not_called()

	def test_unsafe_destination_is_refused_before_existing_files_are_removed(self):
		ws = self.repo / "outputs/workspace"
		ws.mkdir(parents=True)
		marker = ws / "keep.txt"
		marker.write_text("keep", encoding="utf-8")
		with self.assertRaises(SystemExit):
			workspace.create(self.repo, ws, self.task)
		self.assertEqual(marker.read_text(encoding="utf-8"), "keep")

	def test_existing_directory_without_the_harness_marker_is_never_cleared(self):
		destination = self.root / "someone-elses-work"
		destination.mkdir()
		marker = destination / "notes.txt"
		marker.write_text("keep", encoding="utf-8")
		with self.assertRaisesRegex(SystemExit, "did not prepare"):
			workspace.create(self.repo, destination, self.task)
		self.assertEqual(marker.read_text(encoding="utf-8"), "keep")
		self.assertFalse((destination / "ordinary.txt").exists())

	def test_marker_with_other_content_does_not_grant_clearing(self):
		destination = self.root / "lookalike"
		(destination / ".foames-bench").mkdir(parents=True)
		(destination / workspace.OWNER_MARKER).write_text("not ours", encoding="utf-8")
		(destination / "keep.txt").write_text("keep", encoding="utf-8")
		with self.assertRaises(SystemExit):
			workspace.create(self.repo, destination, self.task)
		self.assertTrue((destination / "keep.txt").is_file())

	def test_empty_existing_directory_is_prepared_and_marked(self):
		destination = self.root / "sandbox-mount"
		destination.mkdir()
		ws = workspace.create(self.repo, destination, self.task)
		self.assertEqual((ws / workspace.OWNER_MARKER).read_text(encoding="utf-8"), workspace.OWNER_TEXT)
		self.assertEqual(workspace.collect(ws)["changed"], [])

	def test_prepare_that_fails_while_copying_can_be_retried(self):
		destination = self.root / "interrupted"
		with (
			patch.object(workspace, "_copy_frozen_inputs", side_effect=OSError("disk full")),
			self.assertRaises(OSError),
		):
			workspace.create(self.repo, destination, self.task)
		(destination / "partial.txt").write_text("left by the failed copy", encoding="utf-8")
		ws = workspace.create(self.repo, destination, self.task)
		self.assertFalse((ws / "partial.txt").exists())
		self.assertTrue((ws / "ordinary.txt").is_file())

	def test_discarded_workspace_with_leftovers_can_be_prepared_again(self):
		ws = workspace.create(self.repo, self.root / "rerun", self.task)
		(ws / "stuck.txt").write_text("could not be removed", encoding="utf-8")
		real_rmtree = workspace.shutil.rmtree

		def partial_rmtree(path, onerror=None):
			for child in Path(path).iterdir():
				if child.name == "stuck.txt":
					continue
				if child.is_dir():
					real_rmtree(child, onerror=onerror)
				else:
					child.unlink()

		with patch.object(workspace.shutil, "rmtree", side_effect=partial_rmtree):
			workspace.discard(ws)
		self.assertEqual(sorted(p.name for p in ws.iterdir()), [".foames-bench", "stuck.txt"])
		ws = workspace.create(self.repo, ws, self.task)
		self.assertFalse((ws / "stuck.txt").exists())

	def test_discard_removes_a_finished_workspace(self):
		ws = workspace.create(self.repo, self.root / "done", self.task)
		workspace.discard(ws)
		self.assertFalse(ws.exists())

	def test_read_only_marker_and_files_are_cleared_on_prepare(self):
		ws = workspace.create(self.repo, self.root / "read-only", self.task)
		(ws / "kept-read-only.txt").write_text("left over", encoding="utf-8")
		for path in (ws / workspace.OWNER_MARKER, ws / "kept-read-only.txt"):
			os.chmod(path, stat.S_IREAD)
		ws = workspace.create(self.repo, ws, self.task)
		self.assertFalse((ws / "kept-read-only.txt").exists())
		self.assertEqual((ws / workspace.OWNER_MARKER).read_text(encoding="utf-8"), workspace.OWNER_TEXT)

	@unittest.skipIf(os.name == "nt", "POSIX directory symlink")
	def test_linked_marker_folder_is_never_followed(self):
		outside = self.root / "outside"
		outside.mkdir()
		(outside / "precious.txt").write_text("keep", encoding="utf-8")
		ws = self.root / "linked-marker"
		ws.mkdir()
		(ws / ".foames-bench").symlink_to(outside, target_is_directory=True)
		real_rmtree = workspace.shutil.rmtree

		def rmtree_that_leaves_the_link(path, onerror=None):
			for child in Path(path).iterdir():
				if child.name == ".foames-bench":
					continue
				if child.is_dir():
					real_rmtree(child, onerror=onerror)
				else:
					child.unlink()

		with patch.object(workspace.shutil, "rmtree", side_effect=rmtree_that_leaves_the_link):
			workspace.discard(ws)
		self.assertFalse((outside / workspace.OWNER_MARKER.name).exists())
		with self.assertRaises(SystemExit):
			workspace.create(self.repo, ws, self.task)
		self.assertEqual(sorted(p.name for p in outside.iterdir()), ["precious.txt"])

	def test_links_inside_an_owned_workspace_are_removed_without_entering_them(self):
		outside = self.root / "outside-target"
		outside.mkdir()
		(outside / "precious.txt").write_text("keep", encoding="utf-8")
		ws = workspace.create(self.repo, self.root / "owned-with-link", self.task)
		alias = ws / "alias"
		if os.name == "nt":
			import _winapi

			_winapi.CreateJunction(str(outside), str(alias))
		else:
			alias.symlink_to(outside, target_is_directory=True)
		ws = workspace.create(self.repo, ws, self.task)
		self.assertFalse(os.path.lexists(alias))
		self.assertTrue((outside / "precious.txt").is_file())

	def test_source_and_ancestor_destinations_preserve_the_source(self):
		for destination in (self.repo, self.root):
			with self.subTest(destination=destination):
				with self.assertRaises(SystemExit):
					workspace.create(self.repo, destination, self.task)
				self.assertEqual((self.repo / "ordinary.txt").read_text(encoding="utf-8"), "source")

	def test_existing_linked_checkout_is_never_cleared(self):
		destination = self.repo / ".worktrees/another-task"
		destination.mkdir(parents=True)
		git_pointer = destination / ".git"
		git_pointer.write_text("gitdir: protected-worktree-metadata", encoding="utf-8")
		marker = destination / "uncommitted.txt"
		marker.write_text("unfinished work", encoding="utf-8")
		with self.assertRaises(SystemExit):
			workspace.create(self.repo, destination, self.task)
		self.assertEqual(marker.read_text(encoding="utf-8"), "unfinished work")
		self.assertEqual(git_pointer.read_text(encoding="utf-8"), "gitdir: protected-worktree-metadata")

	def _assert_linked_destination_is_preserved(self, create_link):
		target = self.root / "unrelated-target"
		target.mkdir()
		marker = target / "keep.txt"
		marker.write_text("unfinished work", encoding="utf-8")
		alias = self.root / "alias"
		create_link(target, alias)
		try:
			for destination in (
				alias,
				alias / "nested/workspace",
				alias / ".." / "workspace",
				self.root / "missing" / ".." / "alias/workspace",
			):
				with self.subTest(destination=destination):
					with self.assertRaisesRegex(SystemExit, "symlink or reparse point"):
						workspace.create(self.repo, destination, self.task)
					command = subprocess.run(
						[
							sys.executable,
							"-m",
							"foames_bench",
							"prepare",
							"--task",
							"counter-reset",
							"--repo",
							str(BENCH_ROOT.parent),
							"--dest",
							str(destination),
						],
						cwd=BENCH_ROOT,
						capture_output=True,
						text=True,
						check=False,
					)
					self.assertNotEqual(command.returncode, 0, command.stdout)
					self.assertIn("symlink or reparse point", command.stderr)
					self.assertEqual(marker.read_text(encoding="utf-8"), "unfinished work")
					self.assertFalse((target / "nested").exists())
		finally:
			# Remove the alias itself, never recursively delete through it into the target.
			alias.unlink() if alias.is_symlink() else alias.rmdir()

	@unittest.skipIf(os.name == "nt", "POSIX directory symlink; Windows junction is tested separately")
	def test_symlink_destinations_and_parents_are_never_cleared(self):
		self._assert_linked_destination_is_preserved(
			lambda target, alias: alias.symlink_to(target, target_is_directory=True)
		)

	@unittest.skipUnless(os.name == "nt", "Windows directory junction")
	def test_junction_destinations_and_parents_are_never_cleared(self):
		import _winapi

		self._assert_linked_destination_is_preserved(
			lambda target, alias: _winapi.CreateJunction(str(target), str(alias))
		)
