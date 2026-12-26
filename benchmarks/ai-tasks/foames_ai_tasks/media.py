"""Reading and writing the media formats the tasks use, with the standard library only.

- Images: 8-bit PNG (greyscale, greyscale with alpha, RGB, RGBA; every PNG row filter on
  reading, filter 0 on writing). An ``Image`` holds width, height, channel count and the
  samples row by row.
- Video: a folder of PNG frames named ``000000.png``, ``000001.png`` ... plus ``video.json``
  with ``{"fps": ..., "frames": n}``. Adapters that work with container formats convert at
  their edge; the suite never needs a codec.
- Audio: 16-bit PCM WAV, mono. Samples are floats in [-1, 1].
- 3D: point clouds as text, one ``x y z`` triple per line (``.xyz``), and Wavefront OBJ, of
  which the reader takes the ``v`` vertices and samples points on the ``f`` faces.
"""

from __future__ import annotations

import json
import math
import struct
import wave
import zlib
from dataclasses import dataclass
from pathlib import Path

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class MediaError(ValueError):
    """A media file could not be read."""


@dataclass
class Image:
    width: int
    height: int
    channels: int
    data: bytearray  # row-major, interleaved channels, 8-bit

    @classmethod
    def new(cls, width: int, height: int, channels: int = 1, fill: int | tuple = 0) -> Image:
        if isinstance(fill, int):
            fill = (fill,) * channels
        return cls(width, height, channels, bytearray(bytes(fill) * (width * height)))

    def get(self, x: int, y: int) -> tuple:
        i = (y * self.width + x) * self.channels
        return tuple(self.data[i : i + self.channels])

    def set(self, x: int, y: int, value: int | tuple) -> None:
        if not (0 <= x < self.width and 0 <= y < self.height):
            return
        if isinstance(value, int):
            value = (value,) * self.channels
        i = (y * self.width + x) * self.channels
        self.data[i : i + self.channels] = bytes(max(0, min(255, int(v))) for v in value[: self.channels])

    def gray(self) -> list[float]:
        """Luma samples (0-255) as floats, row-major."""
        c = self.channels
        d = self.data
        if c == 1:
            return [float(v) for v in d]
        if c == 2:
            return [float(d[i]) for i in range(0, len(d), 2)]
        out = []
        for i in range(0, len(d), c):
            out.append(0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2])
        return out

    def rgb(self) -> Image:
        if self.channels == 3:
            return self
        out = Image.new(self.width, self.height, 3)
        for y in range(self.height):
            for x in range(self.width):
                p = self.get(x, y)
                out.set(x, y, (p[0],) * 3 if self.channels <= 2 else p[:3])
        return out


def _chunk(kind: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)


def encode_png(image: Image) -> bytes:
    color_type = {1: 0, 2: 4, 3: 2, 4: 6}[image.channels]
    header = struct.pack(">IIBBBBB", image.width, image.height, 8, color_type, 0, 0, 0)
    stride = image.width * image.channels
    raw = bytearray()
    for y in range(image.height):
        raw.append(0)
        raw += image.data[y * stride : (y + 1) * stride]
    return PNG_SIGNATURE + _chunk(b"IHDR", header) + _chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + _chunk(
        b"IEND", b""
    )


def decode_png(blob: bytes) -> Image:
    if not blob.startswith(PNG_SIGNATURE):
        raise MediaError("not a PNG file")
    pos = 8
    idat = bytearray()
    width = height = channels = None
    palette = None
    while pos < len(blob):
        if pos + 8 > len(blob):
            raise MediaError("truncated PNG chunk")
        (length,) = struct.unpack(">I", blob[pos : pos + 4])
        kind = blob[pos + 4 : pos + 8]
        payload = blob[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            width, height, depth, color_type, _comp, _filt, interlace = struct.unpack(">IIBBBBB", payload)
            if depth != 8:
                raise MediaError(f"only 8-bit PNG is supported, got {depth}-bit")
            if interlace:
                raise MediaError("interlaced PNG is not supported")
            if color_type not in (0, 2, 3, 4, 6):
                raise MediaError(f"unsupported PNG colour type {color_type}")
            channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color_type]
            is_palette = color_type == 3
        elif kind == b"PLTE":
            palette = payload
        elif kind == b"IDAT":
            idat += payload
        elif kind == b"IEND":
            break
    if width is None:
        raise MediaError("PNG has no IHDR")
    try:
        raw = zlib.decompress(bytes(idat))
    except zlib.error as exc:
        raise MediaError(f"corrupt PNG data: {exc}") from exc
    stride = width * channels
    if len(raw) < height * (stride + 1):
        raise MediaError("PNG image data is too short")
    out = bytearray(height * stride)
    prev = bytearray(stride)
    bpp = channels
    for y in range(height):
        start = y * (stride + 1)
        ftype = raw[start]
        line = bytearray(raw[start + 1 : start + 1 + stride])
        if ftype == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif ftype == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif ftype == 3:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 255
        elif ftype == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                line[i] = (line[i] + pred) & 255
        elif ftype != 0:
            raise MediaError(f"bad PNG filter type {ftype}")
        out[y * stride : (y + 1) * stride] = line
        prev = line
    if is_palette:
        if palette is None:
            raise MediaError("palette PNG without PLTE")
        rgb = bytearray()
        for idx in out:
            rgb += palette[idx * 3 : idx * 3 + 3]
        return Image(width, height, 3, rgb)
    return Image(width, height, channels, out)


def write_png(path: str | Path, image: Image) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(encode_png(image))


def read_png(path: str | Path) -> Image:
    try:
        return decode_png(Path(path).read_bytes())
    except OSError as exc:
        raise MediaError(str(exc)) from exc


# ---------------------------------------------------------------- audio


def encode_wav(samples: list[float], rate: int) -> bytes:
    frames = bytearray()
    for s in samples:
        v = int(round(max(-1.0, min(1.0, s)) * 32767))
        frames += struct.pack("<h", v)
    import io

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return buf.getvalue()


def write_wav(path: str | Path, samples: list[float], rate: int) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(encode_wav(samples, rate))


def read_wav(path: str | Path) -> tuple[list[float], int]:
    """Samples (mono, floats) and the sample rate. Stereo files are averaged to mono."""
    try:
        with wave.open(str(path), "rb") as w:
            width = w.getsampwidth()
            chans = w.getnchannels()
            rate = w.getframerate()
            raw = w.readframes(w.getnframes())
    except (OSError, wave.Error, EOFError) as exc:
        raise MediaError(f"cannot read WAV: {exc}") from exc
    if width == 2:
        vals = [v / 32768.0 for v in struct.unpack(f"<{len(raw) // 2}h", raw)]
    elif width == 1:
        vals = [(v - 128) / 128.0 for v in raw]
    elif width == 4:
        vals = [v / 2147483648.0 for v in struct.unpack(f"<{len(raw) // 4}i", raw)]
    else:
        raise MediaError(f"unsupported WAV sample width {width}")
    if chans > 1:
        vals = [sum(vals[i : i + chans]) / chans for i in range(0, len(vals), chans)]
    return vals, rate


def resample(samples: list[float], rate: int, target: int) -> list[float]:
    """Linear-interpolation resampling; enough for scoring, not for listening."""
    if rate == target or not samples:
        return list(samples)
    n = int(len(samples) * target / rate)
    out = []
    step = rate / target
    for i in range(n):
        x = i * step
        j = int(x)
        frac = x - j
        a = samples[j]
        b = samples[j + 1] if j + 1 < len(samples) else a
        out.append(a + (b - a) * frac)
    return out


# ---------------------------------------------------------------- video


def write_frames(folder: str | Path, frames: list[Image], fps: float) -> None:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for i, frame in enumerate(frames):
        write_png(folder / f"{i:06d}.png", frame)
    (folder / "video.json").write_text(json.dumps({"fps": fps, "frames": len(frames)}, sort_keys=True) + "\n")


def read_frames(folder: str | Path) -> tuple[list[Image], float]:
    folder = Path(folder)
    meta_path = folder / "video.json"
    if not meta_path.is_file():
        raise MediaError(f"{folder} has no video.json")
    try:
        meta = json.loads(meta_path.read_text())
        count = int(meta["frames"])
        fps = float(meta["fps"])
    except (ValueError, KeyError, TypeError) as exc:
        raise MediaError(f"bad video.json: {exc}") from exc
    frames = [read_png(folder / f"{i:06d}.png") for i in range(count)]
    return frames, fps


# ---------------------------------------------------------------- 3D


def write_points(path: str | Path, points: list[tuple[float, float, float]]) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("".join(f"{x:.4f} {y:.4f} {z:.4f}\n" for x, y, z in points))


def read_points(path: str | Path, max_points: int = 4096) -> list[tuple[float, float, float]]:
    """Points from an .xyz file, or vertices and face samples from an .obj file."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise MediaError(str(exc)) from exc
    pts: list[tuple[float, float, float]] = []
    if path.suffix.lower() == ".obj":
        verts: list[tuple[float, float, float]] = []
        faces: list[list[int]] = []
        for line in text.splitlines():
            parts = line.split()
            if not parts:
                continue
            try:
                if parts[0] == "v" and len(parts) >= 4:
                    verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
                elif parts[0] == "f" and len(parts) >= 4:
                    idx = [int(p.split("/")[0]) for p in parts[1:]]
                    faces.append([i - 1 if i > 0 else len(verts) + i for i in idx])
            except ValueError as exc:
                raise MediaError(f"bad OBJ line {line!r}") from exc
        pts = list(verts)
        for face in faces:
            if any(i < 0 or i >= len(verts) for i in face):
                raise MediaError("OBJ face refers to a missing vertex")
            for k in range(1, len(face) - 1):
                a, b, c = verts[face[0]], verts[face[k]], verts[face[k + 1]]
                for u, v in ((1 / 3, 1 / 3), (0.5, 0.25), (0.25, 0.5), (0.25, 0.25)):
                    pts.append(tuple(a[d] + u * (b[d] - a[d]) + v * (c[d] - a[d]) for d in range(3)))
    else:
        for line in text.splitlines():
            parts = line.split()
            if not parts:
                continue
            if len(parts) < 3:
                raise MediaError(f"bad point line {line!r}")
            try:
                pts.append((float(parts[0]), float(parts[1]), float(parts[2])))
            except ValueError as exc:
                raise MediaError(f"bad point line {line!r}") from exc
    if not pts:
        raise MediaError("no points")
    if any(not all(math.isfinite(c) for c in p) for p in pts):
        raise MediaError("non-finite coordinate")
    if len(pts) > max_points:
        step = len(pts) / max_points
        pts = [pts[int(i * step)] for i in range(max_points)]
    return pts
