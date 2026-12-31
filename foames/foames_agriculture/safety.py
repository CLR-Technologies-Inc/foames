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

"""Farm safety records: crop protection and fertilizer applications with their re-entry and harvest
holds, animal treatments with their milk and meat withdrawal periods, and agricultural water tests.

Pure: imports nothing from Frappe. A pre-harvest interval of N days means harvest may start N days after
the day of application; a withdrawal period works the same way for milk and meat.
"""

from datetime import date, datetime, timedelta

INPUT_TYPES = (
	"Insecticide",
	"Fungicide",
	"Herbicide",
	"Nematicide",
	"Rodenticide",
	"Growth Regulator",
	"Fertilizer",
	"Soil Amendment",
	"Other",
)

# The organic input check against the National List (7 CFR 205.601 to 205.606).
NOT_CHECKED, ALLOWED, RESTRICTED, PROHIBITED = "Not Checked", "Allowed", "Restricted", "Prohibited"

# Agricultural water uses and results (21 CFR 112.44(a): water for harvest, packing or holding has no
# detectable generic E. coli in 100 mL).
GROWING, HARVEST = "Growing", "Harvest and Post-harvest"
AWAITING, RECORDED, NONE_DETECTED, DO_NOT_USE = (
	"Awaiting Result",
	"Recorded",
	"No Detectable E. coli",
	"Do Not Use",
)


def _as_date(value):
	if value in (None, ""):
		return None
	if isinstance(value, datetime):
		return value.date()
	if isinstance(value, date):
		return value
	return date.fromisoformat(str(value)[:10])


def _as_datetime(value):
	if value in (None, ""):
		return None
	if isinstance(value, datetime):
		return value
	if isinstance(value, date):
		return datetime(value.year, value.month, value.day)
	return datetime.fromisoformat(str(value).replace("T", " ")[:19])


def reentry_from(applied_at, hours):
	"""When people may enter the treated plot again; None without a restricted-entry interval."""
	start = _as_datetime(applied_at)
	if start is None or not hours or float(hours) <= 0:
		return None
	return start + timedelta(hours=float(hours))


def after_days(day, days):
	"""The first day after an interval of ``days`` from ``day``; None without an interval."""
	start = _as_date(day)
	if start is None or not days or int(days) <= 0:
		return None
	return start + timedelta(days=int(days))


def latest(values):
	"""The latest of the given dates, ignoring blanks; None when all are blank."""
	dates = [d for d in (_as_date(v) for v in values) if d]
	return max(dates) if dates else None


def _negative(record, fields):
	return [label for field, label in fields if float(record.get(field) or 0) < 0]


def application_errors(application, season_plots=()):
	"""Problems with a crop input application, as messages."""
	errors = [
		f"{label} cannot be negative"
		for label in _negative(
			application,
			(
				("rate", "The rate"),
				("area_treated_ha", "The area treated"),
				("quantity_used", "The quantity used"),
				("reentry_interval_hours", "The restricted-entry interval"),
				("preharvest_interval_days", "The pre-harvest interval"),
			),
		)
	]
	plot = application.get("facility_zone")
	if plot and season_plots and plot not in season_plots:
		errors.append(f"Plot {plot} is not one of the season's plots")
	return errors


def treatment_errors(treatment, tags=()):
	"""Problems with an animal treatment, as messages."""
	errors = [
		f"{label} cannot be negative"
		for label in _negative(
			treatment,
			(
				("milk_withdrawal_days", "The milk withdrawal period"),
				("meat_withdrawal_days", "The meat withdrawal period"),
			),
		)
	]
	tag = (treatment.get("animal_tag") or "").strip()
	if tag and tag.casefold() not in {t.casefold() for t in tags}:
		errors.append(f"Animal {tag} is not in the group")
	return errors


def treatments_for(tag, treatments):
	"""The treatments that cover one animal: those naming its tag and those given to the whole group."""
	key = (tag or "").strip().casefold()
	return [
		t
		for t in treatments
		if not (t.get("animal_tag") or "").strip() or t["animal_tag"].strip().casefold() == key
	]


def withdrawal_until(treatments):
	"""The last day of withdrawal across treatments: the later of each one's milk and meat dates."""
	return latest([t.get("milk_until") for t in treatments] + [t.get("meat_until") for t in treatments])


def water_result(use, e_coli_per_100ml, result_date=None):
	"""The result of one agricultural water test for its use; Awaiting Result until the laboratory's
	result date is in."""
	if not result_date:
		return AWAITING
	if use == HARVEST:
		return DO_NOT_USE if float(e_coli_per_100ml or 0) > 0 else NONE_DETECTED
	return RECORDED


def water_errors(test):
	"""Problems with an agricultural water test, as messages."""
	errors = []
	if float(test.get("e_coli_per_100ml") or 0) < 0:
		errors.append("The E. coli count cannot be negative")
	sampled, result = _as_date(test.get("sampled_on")), _as_date(test.get("result_date"))
	if sampled and result and result < sampled:
		errors.append("The result date falls before the sampling date")
	return errors
