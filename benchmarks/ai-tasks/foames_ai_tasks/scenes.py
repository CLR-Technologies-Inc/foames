"""Procedural scenes for the image, video and document tasks.

Everything is drawn from simple shapes with a seeded random source: parts on a conveyor,
surface defects, workstation benches, circuit assemblies, labels and document pages. The scenes
are small (64 x 64 pixels for most tasks) so the suite runs on the standard library; adapters
may upscale them.
"""

from __future__ import annotations

import math

from foames_ai_tasks import draw
from foames_ai_tasks.media import Image

COLORS = {
    "red": (200, 40, 40),
    "green": (40, 160, 60),
    "blue": (40, 70, 200),
    "yellow": (220, 200, 40),
    "orange": (230, 130, 30),
    "gray": (128, 128, 128),
    "black": (20, 20, 20),
    "white": (240, 240, 240),
}


def fill_polygon(img: Image, pts: list[tuple[float, float]], color) -> None:
    ys = [p[1] for p in pts]
    for y in range(max(0, int(min(ys))), min(img.height, int(max(ys)) + 1)):
        yc = y + 0.5
        xs = []
        for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
            if (y0 <= yc < y1) or (y1 <= yc < y0):
                xs.append(x0 + (yc - y0) * (x1 - x0) / (y1 - y0))
        xs.sort()
        for a, b in zip(xs[::2], xs[1::2]):
            for x in range(max(0, int(math.ceil(a - 0.5))), min(img.width, int(math.floor(b - 0.5)) + 1)):
                img.set(x, y, color)


def regular_polygon(cx, cy, r, n, rot=0.0):
    return [(cx + r * math.cos(rot + 2 * math.pi * k / n), cy + r * math.sin(rot + 2 * math.pi * k / n)) for k in range(n)]


# ---------------------------------------------------------------- part shapes

PART_TYPES = ["washer", "hex nut", "bracket", "gear", "shaft", "plate", "spring clip", "flange", "t-slot block", "pulley"]


def draw_part(img: Image, kind: str, cx: float, cy: float, size: float, rot: float, color, bg) -> None:
    s = size
    if kind == "washer":
        draw.fill_circle(img, cx, cy, s, color)
        draw.fill_circle(img, cx, cy, s * 0.45, bg)
    elif kind == "hex nut":
        fill_polygon(img, regular_polygon(cx, cy, s, 6, rot), color)
        draw.fill_circle(img, cx, cy, s * 0.4, bg)
    elif kind == "bracket":
        c, si = math.cos(rot), math.sin(rot)
        shape = [(-s, -s), (s, -s), (s, -s * 0.4), (-s * 0.4, -s * 0.4), (-s * 0.4, s), (-s, s)]
        fill_polygon(img, [(cx + x * c - y * si, cy + x * si + y * c) for x, y in shape], color)
    elif kind == "gear":
        pts = []
        for k in range(24):
            r = s if k % 2 == 0 else s * 0.75
            a = rot + 2 * math.pi * k / 24
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        fill_polygon(img, pts, color)
        draw.fill_circle(img, cx, cy, s * 0.25, bg)
    elif kind == "shaft":
        c, si = math.cos(rot), math.sin(rot)
        shape = [(-s * 1.3, -s * 0.25), (s * 1.3, -s * 0.25), (s * 1.3, s * 0.25), (-s * 1.3, s * 0.25)]
        fill_polygon(img, [(cx + x * c - y * si, cy + x * si + y * c) for x, y in shape], color)
    elif kind == "plate":
        c, si = math.cos(rot), math.sin(rot)
        shape = [(-s, -s * 0.7), (s, -s * 0.7), (s, s * 0.7), (-s, s * 0.7)]
        fill_polygon(img, [(cx + x * c - y * si, cy + x * si + y * c) for x, y in shape], color)
        for hx, hy in ((-0.6, -0.4), (0.6, -0.4), (-0.6, 0.4), (0.6, 0.4)):
            draw.fill_circle(img, cx + (hx * c - hy * si) * s, cy + (hx * si + hy * c) * s, s * 0.15, bg)
    elif kind == "spring clip":
        for k in range(3):
            draw.fill_circle(img, cx - s * 0.6 + k * s * 0.6, cy, s * 0.42, color)
            draw.fill_circle(img, cx - s * 0.6 + k * s * 0.6, cy, s * 0.22, bg)
    elif kind == "flange":
        draw.fill_circle(img, cx, cy, s, color)
        draw.fill_circle(img, cx, cy, s * 0.5, bg)
        for k in range(6):
            a = rot + 2 * math.pi * k / 6
            draw.fill_circle(img, cx + 0.75 * s * math.cos(a), cy + 0.75 * s * math.sin(a), s * 0.1, bg)
    elif kind == "t-slot block":
        c, si = math.cos(rot), math.sin(rot)
        shape = [(-s, -s * 0.6), (s, -s * 0.6), (s, -s * 0.1), (s * 0.35, -s * 0.1), (s * 0.35, s * 0.7), (-s * 0.35, s * 0.7), (-s * 0.35, -s * 0.1), (-s, -s * 0.1)]
        fill_polygon(img, [(cx + x * c - y * si, cy + x * si + y * c) for x, y in shape], color)
    elif kind == "pulley":
        draw.fill_circle(img, cx, cy, s, color)
        draw.fill_circle(img, cx, cy, s * 0.8, tuple(max(0, v - 50) for v in color) if isinstance(color, tuple) else max(0, color - 50))
        draw.fill_circle(img, cx, cy, s * 0.2, bg)
    else:
        raise ValueError(kind)


# ---------------------------------------------------------------- surface defects


def surface(rng, size: int = 64, base: int = 150) -> Image:
    """A brushed-metal greyscale surface."""
    img = Image.new(size, size, 1, base)
    for y in range(size):
        streak = int(rng.gauss(0, 6))
        for x in range(size):
            img.data[y * size + x] = max(0, min(255, base + streak + int(rng.gauss(0, 4))))
    return img


DEFECT_KINDS = ["scratch", "pit", "stain"]


def add_defect(img: Image, rng, kind: str, mask: list[int] | None = None, label: int = 1) -> list[float]:
    """Draw a defect; return its box [x, y, w, h]; mark its pixels in ``mask`` with ``label``."""
    size = img.width
    pixels: list[tuple[int, int]] = []
    if kind == "scratch":
        x0, y0 = rng.randint(4, size - 20), rng.randint(4, size - 20)
        length = rng.randint(12, 22)
        ang = rng.uniform(0, math.pi)
        for t in range(length * 2):
            x = int(x0 + math.cos(ang) * t / 2)
            y = int(y0 + math.sin(ang) * t / 2)
            for dx in (0, 1):
                pixels.append((x + dx, y))
        shade = 60
    elif kind == "pit":
        cx, cy, r = rng.randint(8, size - 8), rng.randint(8, size - 8), rng.uniform(2.5, 5)
        pixels = [(x, y) for y in range(size) for x in range(size) if (x - cx) ** 2 + (y - cy) ** 2 <= r * r]
        shade = 45
    else:
        cx, cy = rng.randint(10, size - 10), rng.randint(10, size - 10)
        rx, ry = rng.uniform(4, 9), rng.uniform(3, 7)
        pixels = [(x, y) for y in range(size) for x in range(size) if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1]
        shade = 95
    pixels = [(x, y) for x, y in pixels if 0 <= x < size and 0 <= y < size]
    for x, y in pixels:
        img.data[y * size + x] = max(0, shade + int(rng.gauss(0, 6)))
        if mask is not None:
            mask[y * size + x] = label
    xs = [p[0] for p in pixels]
    ys = [p[1] for p in pixels]
    return [float(min(xs)), float(min(ys)), float(max(xs) - min(xs) + 1), float(max(ys) - min(ys) + 1)]


# ---------------------------------------------------------------- workstation and assemblies

TOOL_SHAPES = {
    "wrench": lambda img, x, y, c: (draw.fill_rect(img, x, y + 3, 12, 3, c), draw.fill_circle(img, x + 13, y + 4, 3.5, c)),
    "screwdriver": lambda img, x, y, c: (draw.fill_rect(img, x, y + 3, 6, 4, c), draw.fill_rect(img, x + 6, y + 4, 8, 2, c)),
    "hammer": lambda img, x, y, c: (draw.fill_rect(img, x + 5, y + 2, 2, 10, c), draw.fill_rect(img, x + 1, y, 10, 4, c)),
    "caliper": lambda img, x, y, c: (draw.fill_rect(img, x, y + 2, 14, 2, c), draw.fill_rect(img, x, y + 2, 2, 8, c), draw.fill_rect(img, x + 8, y + 2, 2, 6, c)),
}
BIN_COLORS = ["red", "blue", "yellow", "green"]


def workstation(rng, tools: list[str], bins: list[str], size: int = 64) -> Image:
    img = Image.new(size, size, 3, (170, 150, 120))  # bench top
    draw.fill_rect(img, 0, 0, size, 12, (90, 90, 100))  # back panel
    for k, color in enumerate(bins):
        draw.fill_rect(img, 3 + k * 15, 2, 12, 9, COLORS[color])
    slots = [(4, 18), (34, 18), (4, 40), (34, 40)]
    for tool, (x, y) in zip(tools, slots):
        TOOL_SHAPES[tool](img, x + rng.randint(0, 6), y + rng.randint(0, 6), COLORS["black"])
    return img


COMPONENTS = ["capacitor", "relay", "fuse", "connector", "heat sink"]
COMPONENT_SLOTS = {"capacitor": (8, 10), "relay": (36, 8), "fuse": (10, 38), "connector": (38, 40), "heat sink": (24, 24)}


def draw_component(img: Image, name: str, x: int, y: int) -> None:
    if name == "capacitor":
        draw.fill_circle(img, x + 6, y + 5, 5, (40, 60, 160))
    elif name == "relay":
        draw.fill_rect(img, x, y, 14, 10, (20, 20, 20))
    elif name == "fuse":
        draw.fill_rect(img, x, y + 3, 14, 4, (230, 230, 200))
    elif name == "connector":
        draw.fill_rect(img, x, y, 14, 8, (240, 240, 240))
        for k in range(5):
            draw.fill_rect(img, x + 1 + k * 3, y + 2, 1, 4, (200, 170, 40))
    else:
        for k in range(5):
            draw.fill_rect(img, x + k * 3, y, 2, 12, (170, 170, 175))


def assembly(rng, present: set[str], size: int = 64, slots: dict | None = None) -> Image:
    """Circuit board with the ``present`` components; others show an empty footprint. When
    ``slots`` is given it receives each component's drawn position."""
    img = Image.new(size, size, 3, (30, 110, 50))  # board
    for k in range(6):
        draw.line(img, 2, 6 + k * 10, size - 3, 6 + k * 10, (190, 160, 60))
    for name in COMPONENTS:
        x, y = COMPONENT_SLOTS[name]
        x += rng.randint(-1, 1)
        y += rng.randint(-1, 1)
        if slots is not None:
            slots[name] = (x, y)
        if name not in present:
            draw.rect_outline(img, x, y, 12, 10, (220, 220, 220))  # empty footprint
            continue
        draw_component(img, name, x, y)
    return img


# ---------------------------------------------------------------- text images


def label_image(text_lines: list[str], width: int = 160, height: int = 40, scale: int = 1, rng=None, noise: int = 0) -> Image:
    img = Image.new(width, height, 1, 235)
    draw.rect_outline(img, 1, 1, width - 2, height - 2, 40)
    y = 5
    for line in text_lines:
        draw.draw_text(img, 5, y, line, 20, scale)
        y += 9 * scale
    if rng is not None and noise:
        draw.add_noise(img, rng, noise)
    return img


def page_image(lines: list[str], width: int = 200, height: int = 160, rng=None, noise: int = 0) -> Image:
    img = Image.new(width, height, 1, 245)
    y = 6
    for line in lines:
        draw.draw_text(img, 6, y, line, 25, 1)
        y += 10
        if y > height - 10:
            break
    if rng is not None and noise:
        draw.add_noise(img, rng, noise)
    return img


def place_parts(rng, img: Image, kinds: list[str], bg, colors: list[str], size_range=(7, 10), masks: list | None = None) -> list[dict]:
    """Draw parts at non-overlapping spots; return ``{"label", "box"}`` per part drawn. A part
    with no free spot is left out. When ``masks`` is a list, one 0/1 mask per drawn part
    (row-major) is appended to it."""
    placed: list[tuple[float, float, float]] = []
    out = []
    for kind in kinds:
        for _ in range(200):
            s = rng.uniform(*size_range)
            reach = s * 1.4
            cx = rng.uniform(reach, img.width - reach)
            cy = rng.uniform(reach, img.height - reach)
            if all((cx - x) ** 2 + (cy - y) ** 2 > (reach + r + 2) ** 2 for x, y, r in placed):
                break
        else:
            continue  # no free spot: leave this part out rather than overlap another
        placed.append((cx, cy, reach))
        rot = rng.uniform(0, math.pi)
        mask = Image.new(img.width, img.height, 1, 0)
        draw_part(mask, kind, cx, cy, s, rot, 255, 0)
        draw_part(img, kind, cx, cy, s, rot, COLORS[rng.choice(colors)], bg)
        on = [i for i, v in enumerate(mask.data) if v]
        xs = [i % img.width for i in on]
        ys = [i // img.width for i in on]
        out.append({"label": kind, "box": [float(min(xs)), float(min(ys)), float(max(xs) - min(xs) + 1), float(max(ys) - min(ys) + 1)]})
        if masks is not None:
            masks.append([1 if v else 0 for v in mask.data])
    return out


# ---------------------------------------------------------------- surface finishes

FINISHES = ["brushed", "bead-blasted", "knurled", "ground"]


def finish(rng, kind: str, size: int = 32) -> Image:
    """A greyscale patch of a machined surface finish."""
    img = Image.new(size, size, 1, 0)
    base = rng.uniform(120, 170)
    phase = rng.uniform(0, 6.3)
    pitch = rng.uniform(3.5, 6)
    streaks = [rng.gauss(0, 10) for _ in range(size)]
    for y in range(size):
        for x in range(size):
            if kind == "brushed":
                v = base + streaks[y] + rng.gauss(0, 4)
            elif kind == "bead-blasted":
                v = base + rng.gauss(0, 14)
            elif kind == "knurled":
                a = math.sin(2 * math.pi * (x + y) / pitch + phase)
                b = math.sin(2 * math.pi * (x - y) / pitch + phase)
                v = base + 30 * max(a, b) + rng.gauss(0, 4)
            else:  # ground: fine streaks with a few deeper grinding lines
                v = base + 0.5 * streaks[y] + rng.gauss(0, 6) - (35 if (y * 7 + int(phase * 10)) % 11 == 0 else 0)
            img.data[y * size + x] = max(0, min(255, int(v)))
    return img


def texture_features(gray: list[float], size: int) -> list[float]:
    """A fixed hand-made feature vector for a greyscale patch: level, contrast, directional
    gradient energy, autocorrelation at three lags in two directions and local variance. It
    stands in for a learned image embedding so the suite ships no model weights."""
    g = [v / 255 for v in gray]
    n = len(g)
    mu = sum(g) / n
    var = sum((v - mu) ** 2 for v in g) / n or 1e-9

    def at(x, y):
        return g[y * size + x]

    dx = sum(abs(at(x + 1, y) - at(x, y)) for y in range(size) for x in range(size - 1)) / (size * (size - 1))
    dy = sum(abs(at(x, y + 1) - at(x, y)) for y in range(size - 1) for x in range(size)) / (size * (size - 1))
    dd = sum(abs(at(x + 1, y + 1) - at(x, y)) for y in range(size - 1) for x in range(size - 1)) / ((size - 1) ** 2)

    def corr(ox, oy):
        pairs = [(at(x, y) - mu) * (at(x + ox, y + oy) - mu) for y in range(size - oy) for x in range(size - ox)]
        return sum(pairs) / len(pairs) / var

    local = []
    for y in range(0, size - 2, 2):
        for x in range(0, size - 2, 2):
            w = [at(x + i, y + j) for j in range(3) for i in range(3)]
            m = sum(w) / 9
            local.append(sum((v - m) ** 2 for v in w) / 9)
    return [mu, math.sqrt(var), dx * 4, dy * 4, dd * 4, dx / (dx + dy + 1e-9), corr(1, 0), corr(0, 1), corr(2, 0), corr(0, 2), corr(4, 0), corr(0, 4), corr(1, 1), 10 * sum(local) / len(local)]


# ---------------------------------------------------------------- machine panel for safety clips

PANEL_STEPS = ["stop the machine", "turn the isolator to OFF", "fit a red padlock to the isolator", "hang a yellow danger tag", "open the guard door"]
RESTART_STEPS = ["close the guard door", "remove the danger tag", "remove the padlock", "turn the isolator to ON", "start the machine"]
MACHINE_COLOURS = {"grey": (120, 125, 135), "blue": (60, 90, 160), "green": (60, 130, 80), "orange": (200, 120, 40)}


def panel(state: dict, size: int = 64) -> Image:
    """A machine with a stack light, a rotary isolator, an optional padlock and tag, and a guard
    door. ``state`` keys: running, isolator_on, locked, tagged, door_open."""
    from foames_ai_tasks import draw

    img = Image.new(size, size, 3, (215, 215, 210))
    draw.fill_rect(img, 4, 14, 34, 44, MACHINE_COLOURS[state.get("colour", "grey")])  # machine body
    door = (40, 40, 45) if state.get("door_open") else (150, 170, 190)
    draw.fill_rect(img, 8, 20, 26, 32, door)  # guard door
    draw.fill_rect(img, 8, 2, 5, 12, (40, 40, 40))  # stack light column
    draw.fill_rect(img, 9, 3, 3, 3, (40, 200, 60) if state.get("running") else (70, 70, 70))
    draw.fill_rect(img, 44, 18, 16, 20, (230, 200, 40))  # isolator housing
    cx, cy = 52, 28
    if state.get("isolator_on"):
        draw.fill_rect(img, cx - 1, cy - 7, 3, 14, (200, 30, 30))
    else:
        draw.fill_rect(img, cx - 7, cy - 1, 14, 3, (200, 30, 30))
    if state.get("locked"):
        draw.rect_outline(img, cx - 3, 38, 7, 5, (220, 20, 20))
        draw.fill_rect(img, cx - 4, 42, 9, 7, (220, 20, 20))
    if state.get("tagged"):
        draw.fill_rect(img, 44, 50, 12, 9, (250, 220, 0))
        draw.line(img, 50, 49, cx, 45, (30, 30, 30))
    return img


def apply_step(state: dict, step: str) -> dict:
    s = dict(state)
    if step == "stop the machine":
        s["running"] = False
    elif step == "turn the isolator to OFF":
        s["isolator_on"] = False
    elif step == "fit a red padlock to the isolator":
        s["locked"] = True
    elif step == "hang a yellow danger tag":
        s["tagged"] = True
    elif step == "open the guard door":
        s["door_open"] = True
    elif step == "close the guard door":
        s["door_open"] = False
    elif step == "remove the danger tag":
        s["tagged"] = False
    elif step == "remove the padlock":
        s["locked"] = False
    elif step == "turn the isolator to ON":
        s["isolator_on"] = True
    elif step == "start the machine":
        s["running"] = True
    return s
