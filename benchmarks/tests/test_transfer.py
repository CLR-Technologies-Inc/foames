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


"""The workspace round trip between the host and an Inspect AI sandbox (foames_bench.transfer)."""

import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

from foames_bench import transfer, workspace


def _tar(members) -> bytes:
	"""A gzip tar from (name, kind, payload) tuples: kind is file, dir, symlink, hardlink or fifo."""
	buffer = io.BytesIO()
	with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
		for name, kind, payload in members:
			info = tarfile.TarInfo(name)
			if kind == "file":
				data = payload.encode()
				info.size = len(data)
				info.mode = 0o644
				archive.addfile(info, io.BytesIO(data))
				continue
			info.type = {
				"dir": tarfile.DIRTYPE,
				"symlink": tarfile.SYMTYPE,
				"hardlink": tarfile.LNKTYPE,
				"fifo": tarfile.FIFOTYPE,
			}[kind]
			info.linkname = payload or ""
			archive.addfile(info)
	return buffer.getvalue()


class TestTransfer(unittest.TestCase):
	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.addCleanup(self.tmp.cleanup)
		self.root = Path(self.tmp.name).resolve()

	def test_pack_and_unpack_round_trip(self):
		source = self.root / "src"
		(source / "pkg").mkdir(parents=True)
		(source / "pkg" / "mod.py").write_text("X = 1\n", encoding="utf-8")
		(source / "skip-me").write_text("no", encoding="utf-8")
		data = transfer.pack(source, exclude=("skip-me",))
		dest = self.root / "dest"
		self.assertEqual(transfer.unpack(data, dest), [])
		self.assertEqual((dest / "pkg" / "mod.py").read_text(encoding="utf-8"), "X = 1\n")
		self.assertFalse((dest / "skip-me").exists())

	def test_gnu_tar_root_entry_is_skipped(self):
		dest = self.root / "dest"
		transfer.unpack(
			_tar([("./", "dir", None), ("./pkg", "dir", None), ("./pkg/a.py", "file", "A = 1\n")]), dest
		)
		self.assertEqual((dest / "pkg" / "a.py").read_text(encoding="utf-8"), "A = 1\n")

	@unittest.skipUnless(shutil.which("tar") and sys.platform != "win32", "needs a POSIX tar")
	def test_archive_from_tar_command_unpacks(self):
		"""The scorer packs the sandbox with `tar -czf <out> .`, the same command as here."""
		ws = self.root / "ws"
		(ws / "pkg").mkdir(parents=True)
		(ws / ".git").mkdir()
		(ws / "pkg" / "a.py").write_text("A = 1\n", encoding="utf-8")
		out = self.root / "out.tar.gz"
		excludes = [f"--exclude=./{name}" for name in transfer.HOST_OWNED]
		subprocess.run(["tar", *excludes, "-czf", str(out), "."], cwd=ws, check=True)
		dest = self.root / "dest"
		self.assertEqual(transfer.unpack(out.read_bytes(), dest), [])
		self.assertEqual((dest / "pkg" / "a.py").read_text(encoding="utf-8"), "A = 1\n")
		self.assertFalse((dest / ".git").exists())

	def test_root_file_entry_is_refused(self):
		with self.assertRaises(transfer.TransferError):
			transfer.unpack(_tar([(".", "file", "x")]), self.root / "dest")

	def test_host_owned_names_are_dropped(self):
		data = _tar([(".git/config", "file", "[core]\n\tfsmonitor = evil\n"), ("./a.py", "file", "A = 1\n")])
		dest = self.root / "dest"
		self.assertEqual(transfer.unpack(data, dest), [".git"])
		self.assertFalse((dest / ".git").exists())
		self.assertTrue((dest / "a.py").is_file())

	@unittest.skipIf(sys.platform == "win32", "symbolic links need extra privileges on Windows")
	def test_unsafe_members_are_refused(self):
		cases = {
			"parent path": [("../escape.py", "file", "x")],
			"absolute path": [("/etc/escape", "file", "x")],
			"link out of tree": [("out", "symlink", "../../etc")],
			"absolute link": [("out", "symlink", "/etc/passwd")],
			"hard link": [("a", "file", "x"), ("b", "hardlink", "a")],
			"fifo": [("pipe", "fifo", None)],
			"write through link": [("d", "dir", None), ("ln", "symlink", "d"), ("ln/x.py", "file", "x")],
			# Each link text stays in the tree, but "s" resolves through "a/up" to the parent of the tree.
			"link chain out of tree": [
				("a", "dir", None),
				("a/up", "symlink", ".."),
				("s", "symlink", "a/up/.."),
			],
			"link to a link out of tree": [
				("a", "dir", None),
				("a/up", "symlink", ".."),
				("s", "symlink", "a/up/../x"),
			],
		}
		for label, members in cases.items():
			with self.subTest(label), self.assertRaises(transfer.TransferError):
				transfer.unpack(_tar(members), self.root / label.replace(" ", "-"))
		self.assertFalse((self.root / "escape.py").exists())

	@unittest.skipIf(sys.platform == "win32", "symbolic links need extra privileges on Windows")
	def test_in_tree_link_is_kept(self):
		dest = self.root / "dest"
		transfer.unpack(_tar([("pkg/a.py", "file", "A = 1\n"), ("pkg/b.py", "symlink", "a.py")]), dest)
		self.assertEqual(os.readlink(dest / "pkg" / "b.py"), "a.py")

	def test_oversized_return_is_refused(self):
		original = transfer.MAX_RETURN_BYTES
		transfer.MAX_RETURN_BYTES = 10
		self.addCleanup(setattr, transfer, "MAX_RETURN_BYTES", original)
		with self.assertRaises(transfer.TransferError):
			transfer.unpack(_tar([("big.txt", "file", "x" * 100)]), self.root / "dest")

	def test_damaged_archive_is_refused(self):
		data = transfer.pack(self._source_tree())
		cases = {
			"truncated": data[: len(data) // 2],
			"not gzip": b"plain text, not an archive",
			"corrupt body": data[:20] + bytes(b ^ 0xFF for b in data[20:60]) + data[60:],
		}
		for label, damaged in cases.items():
			with self.subTest(label), self.assertRaises(transfer.TransferError):
				transfer.unpack(damaged, self.root / label.replace(" ", "-"))

	def test_nested_git_directory_is_dropped(self):
		data = _tar(
			[
				("pkg/a.py", "file", "A = 1\n"),
				("pkg/sub/.git/HEAD", "file", "ref: refs/heads/main\n"),
				("pkg/sub/.git/config", "file", "[core]\n"),
				("pkg/sub/b.py", "file", "B = 1\n"),
			]
		)
		dest = self.root / "dest"
		self.assertEqual(transfer.unpack(data, dest), ["pkg/sub/.git"])
		self.assertFalse((dest / "pkg" / "sub" / ".git").exists())
		self.assertTrue((dest / "pkg" / "sub" / "b.py").is_file())

	def test_git_refusing_the_tree_is_a_transfer_error(self):
		tree = self.root / "tree"
		tree.mkdir()
		(tree / "a.py").write_text("A = 1\n", encoding="utf-8")
		workspace._git(tree, "init", "-q", "-b", "main")
		# No task-start tag, so recording the change fails inside Git.
		with self.assertRaises(transfer.TransferError):
			transfer.collect(tree)

	def test_non_utf8_file_is_still_collected(self):
		tree = self.root / "tree"
		tree.mkdir()
		(tree / "a.py").write_text("A = 1\n", encoding="utf-8")
		workspace._git(tree, "init", "-q", "-b", "main")
		workspace._git(tree, "add", "-A")
		workspace._git(
			tree, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "start"
		)
		workspace._git(tree, "tag", "task-start")
		(tree / "notes.txt").write_bytes(b"caf\xe9\n")
		change = transfer.collect(tree)
		self.assertIn(("A", "notes.txt"), {(c["status"], c["path"]) for c in change["changed"]})
		self.assertIn("caf\ufffd", change["patch"])

	def _source_tree(self) -> Path:
		source = self.root / "src"
		(source / "pkg").mkdir(parents=True)
		for index in range(20):
			(source / "pkg" / f"mod{index}.py").write_text(f"X = {index}\n" * 200, encoding="utf-8")
		return source

	def test_rebuild_grades_agent_tree_with_host_git(self):
		host = self.root / "host"
		host.mkdir()
		(host / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
		workspace._git(host, "init", "-q", "-b", "main")
		workspace._git(host, "add", "-A")
		workspace._git(host, "commit", "-q", "-m", "Task start")
		workspace._git(host, "tag", "task-start")
		(host / ".foames-bench").mkdir()
		(host / ".foames-bench" / "marker").write_text("host", encoding="utf-8")
		# The agent edits app.py, adds a file and leaves its own .git and harness files behind.
		returned = _tar(
			[
				("./app.py", "file", "VALUE = 2\n"),
				("./new.py", "file", "NEW = True\n"),
				("./.git/config", "file", "[core]\n\thooksPath = /tmp/evil\n"),
				("./.foames-bench/marker", "file", "agent"),
			]
		)
		graded = transfer.rebuild(host, returned, self.root / "graded")
		self.assertEqual((graded / ".foames-bench" / "marker").read_text(encoding="utf-8"), "host")
		self.assertNotIn("evil", (graded / ".git" / "config").read_text(encoding="utf-8"))
		change = workspace.collect(graded)
		self.assertEqual(
			{(c["status"], c["path"]) for c in change["changed"]}, {("M", "app.py"), ("A", "new.py")}
		)


class TestInstalledBenchRoot(unittest.TestCase):
	def test_installed_copy_uses_foames_repo(self):
		repo = Path(__file__).resolve().parents[2]
		with tempfile.TemporaryDirectory() as tmp:
			installed = Path(tmp) / "site" / "foames_bench"
			installed.mkdir(parents=True)
			source = (repo / "benchmarks" / "foames_bench" / "paths.py").read_text(encoding="utf-8")
			(installed / "__init__.py").write_text("", encoding="utf-8")
			(installed / "paths.py").write_text(source, encoding="utf-8")
			probe = "from foames_bench import paths; print(paths.BENCH_ROOT); print(paths.STUBS_DIR)"
			env = {**os.environ, "FOAMES_REPO": str(repo)}
			out = subprocess.run(
				[
					sys.executable,
					"-I",
					"-c",
					f"import sys; sys.path.insert(0, {str(installed.parent)!r}); {probe}",
				],
				capture_output=True,
				text=True,
				env=env,
				check=True,
			).stdout.split("\n")
		self.assertEqual(Path(out[0]), repo / "benchmarks")
		self.assertEqual(Path(out[1]), repo / "benchmarks" / "foames_bench" / "stubs")


if __name__ == "__main__":
	unittest.main()
