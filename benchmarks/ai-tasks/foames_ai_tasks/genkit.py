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

"""Checks shared by the generation tasks: reading generated images, clips and sounds, and the
small automatic measures reported beside their rated scores."""

from __future__ import annotations

import itertools

from foames_ai_tasks import media
from foames_ai_tasks import metrics as M
from foames_ai_tasks.scoring import Malformed


def read_image(
	path, min_size: int = 32, max_size: int = 1024, size: tuple[int, int] | None = None
) -> media.Image:
	try:
		img = media.read_png(path)
	except (media.MediaError, OSError) as exc:
		raise Malformed(f"not a readable PNG: {exc}") from None
	if size is not None and (img.width, img.height) != size:
		raise Malformed(f"image is {img.width} x {img.height}; expected {size[0]} x {size[1]}")
	if not (min_size <= img.width <= max_size and min_size <= img.height <= max_size):
		raise Malformed(f"image is {img.width} x {img.height}; each side must be {min_size} to {max_size} px")
	return img


def read_clip(
	path, min_frames: int = 4, max_frames: int = 64, size: tuple[int, int] | None = None, min_size: int = 32
) -> list[media.Image]:
	try:
		frames, _ = media.read_frames(path)
	except (OSError, ValueError) as exc:  # MediaError is a ValueError
		raise Malformed(f"not a readable frame folder: {exc}") from None
	if not min_frames <= len(frames) <= max_frames:
		raise Malformed(f"{len(frames)} frames; {min_frames} to {max_frames} are allowed")
	w, h = frames[0].width, frames[0].height
	if any((f.width, f.height) != (w, h) for f in frames):
		raise Malformed("frames differ in size")
	if size is not None and (w, h) != size:
		raise Malformed(f"frames are {w} x {h}; expected {size[0]} x {size[1]}")
	if min(w, h) < min_size:
		raise Malformed(f"frames are {w} x {h}; each side must be at least {min_size} px")
	return frames


def read_sound(path, min_s: float = 0.2, max_s: float = 10.0) -> tuple[list[float], int]:
	try:
		samples, rate = media.read_wav(path)
	except (OSError, ValueError) as exc:  # MediaError is a ValueError
		raise Malformed(f"not a readable WAV: {exc}") from None
	if not min_s <= len(samples) / rate <= max_s:
		raise Malformed(f"sound is {len(samples) / rate:.2f} s; it must be {min_s} to {max_s} s")
	return samples, rate


def motion(frames: list[media.Image]) -> float:
	"""Mean absolute grey-level change between consecutive frames."""
	if len(frames) < 2:
		return 0.0
	greys = [f.gray() for f in frames]
	diffs = [
		sum(abs(a - b) for a, b in zip(g1, g2, strict=False)) / len(g1)
		for g1, g2 in itertools.pairwise(greys)
	]
	return sum(diffs) / len(diffs)


def first_frame_ssim(frames: list[media.Image], image: media.Image) -> float:
	"""SSIM of the first frame against the input image (same size required by the caller)."""
	return M.ssim(frames[0].gray(), image.gray(), image.width, image.height)


def colour_share(img: media.Image, colour: tuple, tol: float = 60.0) -> float:
	"""Share of pixels within ``tol`` (Euclidean RGB) of ``colour``."""
	rgb = img.rgb()
	d = rgb.data
	n = rgb.width * rgb.height
	hits = 0
	for i in range(0, len(d), 3):
		if (d[i] - colour[0]) ** 2 + (d[i + 1] - colour[1]) ** 2 + (d[i + 2] - colour[2]) ** 2 <= tol * tol:
			hits += 1
	return hits / n


def copy_image(img: media.Image) -> media.Image:
	return media.Image(img.width, img.height, img.channels, bytearray(img.data))


def still_clip_from(image_path, out_dir, frames: int = 8, fps: float = 4.0) -> str:
	"""Write ``frames`` copies of an image as a clip; used by the still-clip baselines."""
	img = media.read_png(image_path)
	dest = out_dir / "video"
	media.write_frames(dest, [img] * frames, fps)
	return str(dest)


def region_change(frames: list[media.Image], box: tuple[int, int, int, int]) -> float:
	"""Mean over pixels inside ``box`` (x, y, w, h) of the largest per-channel change (0-255)
	between the first and last frame. Colour channels catch changes that keep the grey level."""
	x0, y0, w, h = box
	a, b = frames[0].rgb(), frames[-1].rgb()
	width, height = a.width, a.height
	total = n = 0
	for y in range(max(0, y0), min(height, y0 + h)):
		for x in range(max(0, x0), min(width, x0 + w)):
			total += max(abs(p - q) for p, q in zip(a.get(x, y), b.get(x, y), strict=False))
			n += 1
	return total / n if n else 0.0


def tone(
	n: int, rate: int, hz: float, level: float = 0.5, end_hz: float | None = None, fade: float = 0.01
) -> list[float]:
	"""Sine tone (optionally gliding to ``end_hz``) with short fades to avoid clicks."""
	import math

	out = []
	phase = 0.0
	nf = max(1, int(fade * rate))
	for i in range(n):
		f = hz if end_hz is None else hz + (end_hz - hz) * i / max(1, n - 1)
		phase += 2 * math.pi * f / rate
		g = min(1.0, i / nf, (n - 1 - i) / nf)
		out.append(level * g * math.sin(phase))
	return out


def count_bursts(
	samples: list[float], rate: int, frame_s: float = 0.02, rel: float = 0.25, min_gap_s: float = 0.05
) -> int:
	"""Number of separate loud segments: frames whose RMS is above ``rel`` times the loudest
	frame, with gaps shorter than ``min_gap_s`` merged."""
	n = max(1, int(frame_s * rate))
	rms = []
	for i in range(0, len(samples), n):
		chunk = samples[i : i + n]
		rms.append((sum(v * v for v in chunk) / len(chunk)) ** 0.5)
	top = max(rms) if rms else 0.0
	if top <= 1e-6:
		return 0
	on = [r >= rel * top for r in rms]
	gap_frames = max(1, int(min_gap_s / frame_s))
	count, quiet, active = 0, gap_frames, False
	for flag in on:
		if flag:
			if not active and quiet >= gap_frames:
				count += 1
			active, quiet = True, 0
		else:
			quiet += 1
			if quiet >= gap_frames:
				active = False
	return count
