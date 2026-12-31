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

"""Plot boundaries: GeoJSON parsing, area on the sphere and which plot holds a point.

Pure: imports nothing from Frappe. Coordinates are GeoJSON order, longitude then latitude, in
degrees (WGS 84). A boundary is what a Frappe Geolocation field stores: a FeatureCollection, a
Feature or a bare geometry, as a dict or a JSON string. Polygons and MultiPolygons count; a point
drawn as a circle (``properties.point_type == "circle"`` with ``properties.radius`` in metres)
counts as that circle. Other geometries (lines, plain points) carry no area and hold no point.
"""

import json
import math

# Mean Earth radius (IUGG), metres.
EARTH_RADIUS_M = 6371008.8
SQUARE_METRES_PER_HECTARE = 10000.0


class BoundaryError(ValueError):
	"""A boundary that cannot be read as plot geometry."""


def _load(boundary):
	if boundary in (None, "", {}):
		return None
	if isinstance(boundary, str):
		try:
			boundary = json.loads(boundary)
		except ValueError as exc:
			raise BoundaryError(f"Boundary is not valid JSON: {exc}") from exc
	if not isinstance(boundary, dict):
		raise BoundaryError("Boundary must be a GeoJSON object")
	return boundary


def _features(obj):
	kind = obj.get("type")
	if kind == "FeatureCollection":
		for feature in obj.get("features") or []:
			if isinstance(feature, dict):
				yield from _features(feature)
	elif kind == "Feature":
		geometry = obj.get("geometry")
		if isinstance(geometry, dict):
			yield geometry, obj.get("properties") or {}
	elif kind:
		yield obj, {}


def _position(value):
	if not isinstance(value, list | tuple) or len(value) < 2:
		raise BoundaryError(f"A position needs a longitude and a latitude: {value!r}")
	try:
		lon, lat = float(value[0]), float(value[1])
	except (TypeError, ValueError) as exc:
		raise BoundaryError(f"A position needs numbers: {value!r}") from exc
	if not (math.isfinite(lon) and math.isfinite(lat)):
		raise BoundaryError(f"A position needs finite numbers: {value!r}")
	if not -180.0 <= lon <= 180.0 or not -90.0 <= lat <= 90.0:
		raise BoundaryError(f"Longitude must be within ±180 and latitude within ±90: {value!r}")
	return lon, lat


def _ring(value):
	if not isinstance(value, list | tuple):
		raise BoundaryError("A polygon ring must be a list of positions")
	points = [_position(p) for p in value]
	if len(points) > 1 and points[0] == points[-1]:
		points = points[:-1]
	if len(set(points)) < 3:
		raise BoundaryError("A polygon ring needs at least three distinct positions")
	return points


def _polygon(rings):
	if not isinstance(rings, list | tuple) or not rings:
		raise BoundaryError("A polygon needs an outer ring")
	return [_ring(r) for r in rings]


def shapes(boundary):
	"""The areas in a boundary as ``("polygon", [outer, *holes])`` and ``("circle", (lon, lat, m))``."""
	obj = _load(boundary)
	if obj is None:
		return []
	out = []
	for geometry, properties in _features(obj):
		kind = geometry.get("type")
		coords = geometry.get("coordinates")
		if kind == "Polygon":
			out.append(("polygon", _polygon(coords)))
		elif kind == "MultiPolygon":
			if not isinstance(coords, list | tuple):
				raise BoundaryError("A MultiPolygon needs a list of polygons")
			out.extend(("polygon", _polygon(p)) for p in coords)
		elif kind == "Point" and properties.get("point_type") == "circle":
			lon, lat = _position(coords)
			try:
				radius = float(properties.get("radius"))
			except (TypeError, ValueError) as exc:
				raise BoundaryError("A circle needs a radius in metres") from exc
			if not math.isfinite(radius) or radius <= 0:
				raise BoundaryError("A circle needs a positive radius in metres")
			out.append(("circle", (lon, lat, radius)))
	return out


def points(boundary):
	"""The plain points in a boundary (not circles) as ``(lon, lat)``, for plots marked by one point."""
	obj = _load(boundary)
	if obj is None:
		return []
	out = []
	for geometry, properties in _features(obj):
		if properties.get("point_type") == "circle":
			continue
		kind, coords = geometry.get("type"), geometry.get("coordinates")
		if kind == "Point":
			out.append(_position(coords))
		elif kind == "MultiPoint":
			if not isinstance(coords, list | tuple):
				raise BoundaryError("A MultiPoint needs a list of positions")
			out.extend(_position(c) for c in coords)
	return out


def ring_area_m2(ring):
	"""Area enclosed by one ring on the sphere, in square metres (always positive).

	Sums each edge's longitude step times the sines of its end latitudes, the standard spherical
	polygon area; within a fraction of a percent of the ellipsoidal area at plot and field size."""
	total = 0.0
	count = len(ring)
	for i in range(count):
		lon1, lat1 = ring[i]
		lon2, lat2 = ring[(i + 1) % count]
		step = math.radians(lon2 - lon1)
		if step > math.pi:
			step -= 2 * math.pi
		elif step < -math.pi:
			step += 2 * math.pi
		total += step * (2 + math.sin(math.radians(lat1)) + math.sin(math.radians(lat2)))
	return abs(total) * EARTH_RADIUS_M * EARTH_RADIUS_M / 2.0


def area_m2(boundary):
	"""Total area of a boundary in square metres: outer rings less their holes, plus circles."""
	total = 0.0
	for kind, value in shapes(boundary):
		if kind == "polygon":
			outer, *holes = value
			total += max(ring_area_m2(outer) - sum(ring_area_m2(h) for h in holes), 0.0)
		else:
			total += math.pi * value[2] * value[2]
	return total


def area_hectares(boundary, digits=4):
	return round(area_m2(boundary) / SQUARE_METRES_PER_HECTARE, digits)


def _unwrap(ring):
	"""The ring with each longitude step taken the short way round, so a ring across the
	antimeridian runs continuously (for example 179.9 to 180.1 in place of 179.9 to -179.9)."""
	out = [ring[0]]
	for lon, lat in ring[1:]:
		step = lon - out[-1][0]
		if step > 180.0:
			step -= 360.0
		elif step < -180.0:
			step += 360.0
		out.append((out[-1][0] + step, lat))
	return out


def _ray_cast(lon, lat, ring):
	inside = False
	count = len(ring)
	for i in range(count):
		x1, y1 = ring[i]
		x2, y2 = ring[i - 1]
		if (y1 > lat) != (y2 > lat):
			cross = x1 + (lat - y1) * (x2 - x1) / (y2 - y1)
			if lon < cross:
				inside = not inside
	return inside


def _in_ring(lon, lat, ring):
	"""Whether a point lies inside a ring, for rings on either side of or across the antimeridian."""
	ring = _unwrap(ring)
	return any(_ray_cast(lon + shift, lat, ring) for shift in (0.0, 360.0, -360.0))


def distance_m(lon1, lat1, lon2, lat2):
	"""Great-circle distance in metres (haversine)."""
	p1, p2 = math.radians(lat1), math.radians(lat2)
	dp, dl = p2 - p1, math.radians(lon2 - lon1)
	h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
	return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


def contains(boundary, longitude, latitude):
	"""Whether a point lies inside the boundary (inside an outer ring and outside its holes)."""
	lon, lat = _position([longitude, latitude])
	for kind, value in shapes(boundary):
		if kind == "polygon":
			outer, *holes = value
			if _in_ring(lon, lat, outer) and not any(_in_ring(lon, lat, h) for h in holes):
				return True
		elif distance_m(lon, lat, value[0], value[1]) <= value[2]:
			return True
	return False


def locate(zones, longitude, latitude):
	"""The zones whose boundary holds the point, smallest first, so the first is the most specific.

	``zones`` is an iterable of dicts with ``name`` and ``boundary``; zones without a readable
	boundary are passed over. Returns ``[{"name", "area_ha"}]``."""
	found = []
	for zone in zones:
		try:
			if zone.get("boundary") and contains(zone["boundary"], longitude, latitude):
				found.append((area_m2(zone["boundary"]), zone["name"]))
		except BoundaryError:
			continue
	# Sort on the exact area; two zones can share the rounded hectares shown.
	return [
		{"name": name, "area_ha": round(area / SQUARE_METRES_PER_HECTARE, 4)} for area, name in sorted(found)
	]
