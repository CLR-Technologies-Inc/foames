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

"""Deforestation-free lots under the EU Deforestation Regulation (Regulation (EU) 2023/1115 as amended
by Regulation (EU) 2025/2650): which crops and herds are in scope, the plot geolocation the EU
information system imports, and what a lot still needs before its due diligence statement.

Pure: imports nothing from Frappe. The GeoJSON follows the information system's import format: a
FeatureCollection in WGS 84, longitude then latitude, at most six decimals, with Point, Polygon or
MultiPolygon geometry and the ProducerName, ProducerCountry, ProductionPlace and Area properties.
"""

import math

from foames.foames_agriculture import geo

# Commodities in Annex I that a farm grows or raises. Cattle come in through Livestock Group.
COMMODITIES = ("Coffee", "Cocoa", "Oil Palm", "Rubber", "Soya", "Wood")
CATTLE = "Cattle"

# Land must not have been deforested after this date.
CUTOFF_DATE = "2020-12-31"

# Plots of more than this many hectares need a polygon, except for cattle (Article 2(28)).
POLYGON_ABOVE_HA = 4.0

# The information system keeps six decimals of each coordinate.
DECIMALS = 6

NOT_CHECKED = "Not Checked"
DEFORESTATION_FREE = "Deforestation-free"
DEFORESTED = "Deforested After Cutoff"
LEGAL = "Legally Produced"
NOT_LEGAL = "Not Legally Produced"


def _round(position):
	return [round(position[0], DECIMALS), round(position[1], DECIMALS)]


def _closed(ring):
	out = [_round(p) for p in ring]
	return [*out, out[0]]


def _polygon_geometry(polygons, area_ha):
	"""A Polygon, or a MultiPolygon for several, with the plot's area and errors."""
	if any(len(rings) > 1 for rings in polygons):
		return None, 0.0, ["has a polygon with a hole, which the EU information system refuses"]
	coords = [[_closed(rings[0])] for rings in polygons]
	if len(coords) == 1:
		return {"type": "Polygon", "coordinates": coords[0]}, float(area_ha or 0), []
	return {"type": "MultiPolygon", "coordinates": coords}, float(area_ha or 0), []


def _point_geometry(shapes, marks, area_ha, cattle):
	"""A Point for a plot drawn as a circle or marked by a point, with its area and errors."""
	circles = [value for kind, value in shapes if kind == "circle"]
	if circles:
		lon, lat, radius = circles[0]
		point, area = (lon, lat), math.pi * radius * radius / geo.SQUARE_METRES_PER_HECTARE
	elif marks:
		point, area = marks[0], float(area_ha or 0)
	else:
		return None, 0.0, ["has no boundary or point"]
	area = round(area, 4)
	if area > POLYGON_ABOVE_HA and not cattle:
		return None, area, [f"covers {area} ha, and plots over {POLYGON_ABOVE_HA:g} ha need a polygon"]
	return {"type": "Point", "coordinates": _round(point)}, area, []


def plot_geometry(boundary, area_ha=0.0, cattle=False):
	"""One plot's geometry for the information system and the problems with it.

	Returns ``(geometry, area_ha, errors)``. Polygons export as a Polygon, or a MultiPolygon for
	several; a plot drawn as a circle or marked by a point exports as a Point with its area. A plot of
	more than 4 ha needs a polygon unless it holds cattle."""
	try:
		shapes = geo.shapes(boundary)
		marks = geo.points(boundary)
	except geo.BoundaryError as exc:
		return None, 0.0, [str(exc)]
	polygons = [rings for kind, rings in shapes if kind == "polygon"]
	if polygons:
		return _polygon_geometry(polygons, area_ha)
	return _point_geometry(shapes, marks, area_ha, cattle)


def plot_feature(plot, producer=None, country=None, cattle=False):
	"""A GeoJSON Feature for one plot dict (``name``, ``boundary``, ``area_ha``) and its errors."""
	geometry, area, errors = plot_geometry(plot.get("boundary"), plot.get("area_ha"), cattle)
	name = plot.get("title") or plot.get("name")
	if errors:
		return None, [f"Plot {name} {e}" for e in errors]
	properties = {"ProductionPlace": name}
	if producer:
		properties["ProducerName"] = producer
	if country:
		properties["ProducerCountry"] = country.upper()
	if geometry["type"] == "Point" and area:
		properties["Area"] = area
	return {"type": "Feature", "properties": properties, "geometry": geometry}, []


def lot_geolocation(plots, producer=None, country=None, cattle=False):
	"""The lot's FeatureCollection and the plots that could not be placed in it."""
	features, errors = [], []
	for plot in plots:
		feature, problems = plot_feature(plot, producer, country, cattle)
		errors.extend(problems)
		if feature:
			features.append(feature)
	return {"type": "FeatureCollection", "features": features}, errors


def readiness(lot, plot_count, geolocation_errors=()):
	"""What a lot still needs before its due diligence statement or simplified declaration, as
	messages; empty when the lot is ready.

	``lot`` holds ``eudr_country``, ``eudr_land_check``, ``eudr_legality_check`` and
	``eudr_reference``."""
	needs = []
	if not lot.get("eudr_country"):
		needs.append("the country of production")
	if not plot_count:
		needs.append("at least one plot or establishment")
	needs.extend(geolocation_errors)
	land = lot.get("eudr_land_check") or NOT_CHECKED
	if land == DEFORESTED:
		needs.append(f"land deforested after {CUTOFF_DATE}, which keeps the lot off the EU market")
	elif land != DEFORESTATION_FREE:
		needs.append(f"the check that the land was not deforested after {CUTOFF_DATE}")
	legality = lot.get("eudr_legality_check") or NOT_CHECKED
	if legality == NOT_LEGAL:
		needs.append("production that breaks the laws of the country of production")
	elif legality != LEGAL:
		needs.append("the check that the lot was produced under the laws of the country of production")
	if not lot.get("eudr_reference"):
		needs.append("the due diligence statement reference or simplified declaration identifier")
	return needs
