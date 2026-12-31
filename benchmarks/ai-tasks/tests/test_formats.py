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

"""The YAML subset reader and the JSON-schema subset."""

import typing
import unittest

from foames_ai_tasks import media, schema, taskkit, yamlsub

from tests import helpers

try:
	import yaml as pyyaml
except ImportError:  # the suite runs on the standard library alone
	pyyaml = None


class YamlSubset(unittest.TestCase):
	def test_block_and_flow(self):
		text = (
			"a: 1\nb: [x, 'y z', 2.5]\nc:\n  d: true\n  e: null\nf:\n  - {g: h, i: [1, 2]}\n  - plain text\n"
		)
		self.assertEqual(
			yamlsub.loads(text),
			{
				"a": 1,
				"b": ["x", "y z", 2.5],
				"c": {"d": True, "e": None},
				"f": [{"g": "h", "i": [1, 2]}, "plain text"],
			},
		)

	def test_block_scalars(self):
		self.assertEqual(yamlsub.loads("d: >-\n  one\n  two\n"), {"d": "one two"})
		self.assertEqual(yamlsub.loads("d: |\n  one\n  two\n"), {"d": "one\ntwo\n"})

	def test_comments_and_quotes(self):
		self.assertEqual(yamlsub.loads("a: 'x # y'  # comment\nb: \"q\\n\"\n"), {"a": "x # y", "b": "q\n"})

	def test_rejects_unsupported_yaml(self):
		for bad in ("a: &x 1\nb: *x\n", "a: !!str 1\n", "---\na: 1\n---\nb: 2\n", "a: 1\na: 2\n"):
			with self.subTest(bad=bad), self.assertRaises(yamlsub.YamlSubsetError):
				yamlsub.loads(bad)

	@unittest.skipIf(pyyaml is None, "PyYAML is not installed")
	def test_every_suite_file_reads_like_pyyaml(self):
		files = sorted((helpers.SUITE / "tasks").glob("*/*.yaml"))
		self.assertGreater(len(files), 100)
		for path in files:
			with self.subTest(file=str(path.relative_to(helpers.SUITE))):
				text = path.read_text(encoding="utf-8")
				self.assertEqual(yamlsub.loads(text), pyyaml.safe_load(text))


class TaskKit(unittest.TestCase):
	def test_example_refuses_an_unknown_kind(self):
		with self.assertRaises(ValueError):
			taskkit.example("bad", "partly-correct", [], [])
		self.assertEqual("correct", taskkit.example("ok", "correct", [], [])["kind"])


class SchemaSubset(unittest.TestCase):
	S: typing.ClassVar[dict] = {
		"type": "object",
		"required": ["label", "boxes"],
		"properties": {
			"label": {"type": "string", "enum": ["ok", "defect"]},
			"boxes": {
				"type": "array",
				"maxItems": 2,
				"items": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4},
			},
		},
	}

	def test_valid(self):
		self.assertEqual(schema.validate({"label": "ok", "boxes": [[0, 0, 1, 2.5]]}, self.S), [])

	def test_errors(self):
		errs = schema.validate({"label": "maybe", "boxes": [[0, 0, 1]]}, self.S)
		self.assertTrue(any("not one of" in e for e in errs))
		self.assertTrue(any("fewer than 4" in e for e in errs))
		self.assertTrue(
			schema.validate({"label": "ok"}, self.S)[0].endswith("missing required property 'boxes'")
		)
		self.assertEqual(schema.validate(True, {"type": "number"}), ["$: expected number, got bool"])

	def test_path_fields(self):
		s = {
			"type": "object",
			"properties": {
				"image": {"type": "string", "format": "path"},
				"meta": {"type": "object", "properties": {"mask": {"type": "string", "format": "path"}}},
			},
		}
		self.assertEqual(sorted(schema.path_fields(s)), [("image",), ("meta", "mask")])


class PngReader(unittest.TestCase):
	@staticmethod
	def _palette_png(index: int) -> bytes:
		import struct
		import zlib

		def chunk(kind, data):
			body = kind + data
			return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

		ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 3, 0, 0, 0)
		plte = bytes([255, 0, 0])  # one entry
		idat = zlib.compress(bytes([0, index]))
		return (
			b"\x89PNG\r\n\x1a\n"
			+ chunk(b"IHDR", ihdr)
			+ chunk(b"PLTE", plte)
			+ chunk(b"IDAT", idat)
			+ chunk(b"IEND", b"")
		)

	def test_palette_png_reads(self):
		img = media.decode_png(self._palette_png(0))
		self.assertEqual(bytes(img.data), bytes([255, 0, 0]))

	def test_palette_index_outside_the_palette_is_rejected(self):
		with self.assertRaises(media.MediaError):
			media.decode_png(self._palette_png(5))


if __name__ == "__main__":
	unittest.main()
