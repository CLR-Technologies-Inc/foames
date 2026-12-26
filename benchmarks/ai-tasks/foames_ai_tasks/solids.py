"""Surface point samples of simple solids (millimetres, Z up) for the 3D tasks."""

from __future__ import annotations

import math


def _grid(n: int):
    return [(i + 0.5) / n for i in range(n)]


def box_with_bore(sx: float, sy: float, sz: float, bore: float = 0.0, step: float = 2.0) -> list[tuple[float, float, float]]:
    """A box centred on the origin in x and y, from z = 0 to sz, with an optional vertical
    through bore of diameter ``bore`` on the z axis. Points lie on the faces about ``step`` apart."""
    pts = []
    r = bore / 2
    nx, ny, nz = max(2, int(sx / step)), max(2, int(sy / step)), max(2, int(sz / step))
    for u in _grid(nx):
        for v in _grid(ny):
            x, y = (u - 0.5) * sx, (v - 0.5) * sy
            if r and x * x + y * y < r * r:
                continue
            pts += [(x, y, 0.0), (x, y, sz)]
    for u in _grid(nx):
        for w in _grid(nz):
            x, z = (u - 0.5) * sx, w * sz
            pts += [(x, -sy / 2, z), (x, sy / 2, z)]
    for v in _grid(ny):
        for w in _grid(nz):
            y, z = (v - 0.5) * sy, w * sz
            pts += [(-sx / 2, y, z), (sx / 2, y, z)]
    if r:
        pts += _bore(r, sz, step)
    return pts


def cylinder_with_bore(d: float, h: float, bore: float = 0.0, step: float = 2.0) -> list[tuple[float, float, float]]:
    pts = []
    R, r = d / 2, bore / 2
    n = max(8, int(2 * math.pi * R / step))
    nz = max(2, int(h / step))
    for k in range(n):
        a = 2 * math.pi * (k + 0.5) / n
        for w in _grid(nz):
            pts.append((R * math.cos(a), R * math.sin(a), w * h))
    rings = max(1, int((R - r) / step))
    for j in range(rings):
        rr = r + (j + 0.5) * (R - r) / rings
        m = max(6, int(2 * math.pi * rr / step))
        for k in range(m):
            a = 2 * math.pi * (k + 0.5) / m
            pts += [(rr * math.cos(a), rr * math.sin(a), 0.0), (rr * math.cos(a), rr * math.sin(a), h)]
    if r:
        pts += _bore(r, h, step)
    return pts


def _bore(r: float, h: float, step: float):
    n = max(8, int(2 * math.pi * r / step))
    nz = max(2, int(h / step))
    return [(r * math.cos(2 * math.pi * (k + 0.5) / n), r * math.sin(2 * math.pi * (k + 0.5) / n), w * h) for k in range(n) for w in _grid(nz)]


def bbox(points) -> tuple[list[float], list[float]]:
    lo = [min(p[i] for p in points) for i in range(3)]
    hi = [max(p[i] for p in points) for i in range(3)]
    return lo, hi


def bore_diameter(points) -> float | None:
    """Diameter of a vertical bore through the bounding-box centre, estimated from points at
    mid-height that lie well inside the outer outline; None when there are none."""
    lo, hi = bbox(points)
    cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    h = hi[2] - lo[2]
    inner = 0.8 * min(hi[0] - lo[0], hi[1] - lo[1]) / 2
    radii = sorted(
        math.hypot(p[0] - cx, p[1] - cy)
        for p in points
        if lo[2] + 0.2 * h < p[2] < hi[2] - 0.2 * h and math.hypot(p[0] - cx, p[1] - cy) < inner
    )
    if len(radii) < 4:
        return None
    return 2 * radii[len(radii) // 2]


# ---------------------------------------------------------------- composite parts and views
# A part is a list of primitives: {"kind": "box", "c": [x, y], "z0", "size": [sx, sy, sz], "bore"}
# or {"kind": "cyl", "c": [x, y], "z0", "d", "h", "bore"}. Bores are vertical and centred.


def _inside(prim, x, y, z, eps=1e-6) -> bool:
    cx, cy = prim["c"]
    r = prim.get("bore", 0) / 2
    if math.hypot(x - cx, y - cy) < r - eps:
        return False
    if prim["kind"] == "box":
        sx, sy, sz = prim["size"]
        return abs(x - cx) <= sx / 2 + eps and abs(y - cy) <= sy / 2 + eps and prim["z0"] - eps <= z <= prim["z0"] + sz + eps
    return math.hypot(x - cx, y - cy) <= prim["d"] / 2 + eps and prim["z0"] - eps <= z <= prim["z0"] + prim["h"] + eps


def part_points(part, step: float = 2.0) -> list[tuple[float, float, float]]:
    """Surface samples of a union of primitives; samples inside another primitive are dropped."""
    out = []
    for k, prim in enumerate(part):
        if prim["kind"] == "box":
            pts = box_with_bore(*prim["size"], prim.get("bore", 0), step)
        else:
            pts = cylinder_with_bore(prim["d"], prim["h"], prim.get("bore", 0), step)
        cx, cy = prim["c"]
        for x, y, z in pts:
            p = (x + cx, y + cy, z + prim["z0"])
            if not any(_inside(q, *p, eps=-1e-6) for j, q in enumerate(part) if j != k):
                out.append(p)
    return out


def depth_views(part, size: int = 64) -> dict:
    """Top, front and side depth images of a part centred in a 64 mm cube (1 mm per pixel).
    Pixel 0 = no surface; otherwise brighter is nearer the camera (see the task README)."""
    from foames_ai_tasks.media import Image

    half = size / 2
    top = Image.new(size, size, 1, 0)
    front = Image.new(size, size, 1, 0)
    side = Image.new(size, size, 1, 0)
    for j in range(size):
        for i in range(size):
            a = i - half + 0.5
            b = half - j - 0.5  # top view: y; front and side views: z from 0 at the bottom row
            zb = size - j - 0.5
            best_top = None
            best_front = None
            best_side = None
            for prim in part:
                cx, cy = prim["c"]
                r = prim.get("bore", 0) / 2
                z0 = prim["z0"]
                if prim["kind"] == "box":
                    sx, sy, sz = prim["size"]
                    if abs(a - cx) <= sx / 2 and abs(b - cy) <= sy / 2 and math.hypot(a - cx, b - cy) >= r:
                        best_top = max(best_top or -1, z0 + sz)
                    if abs(a - cx) <= sx / 2 and z0 <= zb <= z0 + sz:
                        best_front = min(best_front if best_front is not None else 1e9, cy - sy / 2)
                    if abs(a - cy) <= sy / 2 and z0 <= zb <= z0 + sz:
                        best_side = max(best_side if best_side is not None else -1e9, cx + sx / 2)
                else:
                    R, h = prim["d"] / 2, prim["h"]
                    if r <= math.hypot(a - cx, b - cy) <= R:
                        best_top = max(best_top or -1, z0 + h)
                    if abs(a - cx) <= R and z0 <= zb <= z0 + h:
                        best_front = min(best_front if best_front is not None else 1e9, cy - math.sqrt(R * R - (a - cx) ** 2))
                    if abs(a - cy) <= R and z0 <= zb <= z0 + h:
                        best_side = max(best_side if best_side is not None else -1e9, cx + math.sqrt(R * R - (a - cy) ** 2))
            if best_top is not None:
                top.data[j * size + i] = 1 + int(round(best_top * 3.5))
            if best_front is not None:
                front.data[j * size + i] = 1 + int(round((half - best_front) * 3.5))
            if best_side is not None:
                side.data[j * size + i] = 1 + int(round((best_side + half) * 3.5))
    return {"top": top, "front": front, "side": side}
