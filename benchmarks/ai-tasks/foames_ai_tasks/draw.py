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

"""Drawing primitives and a 5x7 bitmap font for the synthetic image datasets.

The font covers A-Z, 0-9, space and ``-.:/%#+()=,``. It was drawn for this suite, so rendered
labels, nameplates and manual pages carry no third-party typeface.
"""

from __future__ import annotations

from foames_ai_tasks.media import Image

_GLYPHS = {
	"A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
	"B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
	"C": ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
	"D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
	"E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
	"F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
	"G": ["01110", "10001", "10000", "10111", "10001", "10001", "01111"],
	"H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
	"I": ["01110", "00100", "00100", "00100", "00100", "00100", "01110"],
	"J": ["00111", "00010", "00010", "00010", "00010", "10010", "01100"],
	"K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
	"L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
	"M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
	"N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
	"O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
	"P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
	"Q": ["01110", "10001", "10001", "10001", "10101", "10010", "01101"],
	"R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
	"S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
	"T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
	"U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
	"V": ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
	"W": ["10001", "10001", "10001", "10101", "10101", "10101", "01010"],
	"X": ["10001", "10001", "01010", "00100", "01010", "10001", "10001"],
	"Y": ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
	"Z": ["11111", "00001", "00010", "00100", "01000", "10000", "11111"],
	"0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
	"1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
	"2": ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
	"3": ["11111", "00010", "00100", "00010", "00001", "10001", "01110"],
	"4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
	"5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
	"6": ["00110", "01000", "10000", "11110", "10001", "10001", "01110"],
	"7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
	"8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
	"9": ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
	" ": ["00000"] * 7,
	"-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
	".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
	":": ["00000", "01100", "01100", "00000", "01100", "01100", "00000"],
	"/": ["00000", "00001", "00010", "00100", "01000", "10000", "00000"],
	"%": ["11000", "11001", "00010", "00100", "01000", "10011", "00011"],
	"#": ["01010", "01010", "11111", "01010", "11111", "01010", "01010"],
	"+": ["00000", "00100", "00100", "11111", "00100", "00100", "00000"],
	"(": ["00010", "00100", "01000", "01000", "01000", "00100", "00010"],
	")": ["01000", "00100", "00010", "00010", "00010", "00100", "01000"],
	"=": ["00000", "00000", "11111", "00000", "11111", "00000", "00000"],
	",": ["00000", "00000", "00000", "00000", "01100", "00100", "01000"],
}
CHARSET = frozenset(_GLYPHS)
GLYPH_W, GLYPH_H = 5, 7


def text_width(text: str, scale: int = 1) -> int:
	return len(text) * (GLYPH_W + 1) * scale - scale if text else 0


def draw_text(img: Image, x: int, y: int, text: str, color: int | tuple = 0, scale: int = 1) -> None:
	for k, ch in enumerate(text.upper()):
		glyph = _GLYPHS.get(ch, _GLYPHS["#"])
		ox = x + k * (GLYPH_W + 1) * scale
		for gy, row in enumerate(glyph):
			for gx, bit in enumerate(row):
				if bit == "1":
					fill_rect(img, ox + gx * scale, y + gy * scale, scale, scale, color)


def fill_rect(img: Image, x: int, y: int, w: int, h: int, color: int | tuple) -> None:
	for yy in range(max(0, y), min(img.height, y + h)):
		for xx in range(max(0, x), min(img.width, x + w)):
			img.set(xx, yy, color)


def rect_outline(img: Image, x: int, y: int, w: int, h: int, color: int | tuple) -> None:
	for xx in range(x, x + w):
		img.set(xx, y, color)
		img.set(xx, y + h - 1, color)
	for yy in range(y, y + h):
		img.set(x, yy, color)
		img.set(x + w - 1, yy, color)


def fill_circle(img: Image, cx: float, cy: float, r: float, color: int | tuple) -> None:
	r2 = r * r
	for yy in range(max(0, int(cy - r - 1)), min(img.height, int(cy + r + 2))):
		for xx in range(max(0, int(cx - r - 1)), min(img.width, int(cx + r + 2))):
			if (xx - cx) ** 2 + (yy - cy) ** 2 <= r2:
				img.set(xx, yy, color)


def line(img: Image, x0: int, y0: int, x1: int, y1: int, color: int | tuple) -> None:
	dx, dy = abs(x1 - x0), -abs(y1 - y0)
	sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
	err = dx + dy
	while True:
		img.set(x0, y0, color)
		if x0 == x1 and y0 == y1:
			return
		e2 = 2 * err
		if e2 >= dy:
			err += dy
			x0 += sx
		if e2 <= dx:
			err += dx
			y0 += sy


def cross(img: Image, cx: int, cy: int, size: int, color: int | tuple) -> None:
	line(img, cx - size, cy, cx + size, cy, color)
	line(img, cx, cy - size, cx, cy + size, color)


def add_noise(img: Image, rng, amount: int) -> None:
	"""Add uniform noise of +-amount to every sample (deterministic for a seeded rng)."""
	d = img.data
	for i in range(len(d)):
		v = d[i] + int((rng.random() * 2 - 1) * amount)
		d[i] = 0 if v < 0 else (255 if v > 255 else v)
