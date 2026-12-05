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

"""Posting rules for the ERPNext outbox: which operations exist, what each needs, how a posting is
made idempotent, how an error is classified and when a failed posting is retried.

ERPNext lives on the same site as FoaMES, so a posting and the outbox record that tracks it are
written in one database transaction: either both are committed or neither is. That removes the
"did it arrive?" question a remote ERP has. Idempotency still matters for two reasons: a caller
may queue the same business event twice (every posting carries an idempotency key, and the queue
keeps one record per key), and a document may already exist in ERPNext from an earlier attempt or
a manual entry (every document FoaMES creates carries a marker, and the marker is looked up
before posting again).

This module has no Frappe imports; the ERPNext Outbox DocType applies these rules.
"""

import hashlib
from dataclasses import dataclass

MARKER_PREFIX = "FOAMES-"
BASE_DELAY_SECONDS = 60
MAX_DELAY_SECONDS = 6 * 3600
MAX_ATTEMPTS = 10

# Stock Entry purposes a Work Order accepts from FoaMES.
STOCK_ENTRY_PURPOSES = (
	"Material Transfer for Manufacture",
	"Manufacture",
	"Material Consumption for Manufacture",
)
WORK_ORDER_STATUSES = ("Stopped", "Resumed", "Closed")
# The statuses ERPNext's Workstation (and its Plant Floor page) knows.
WORKSTATION_STATUSES = ("Production", "Off", "Idle", "Problem", "Maintenance", "Setup")
# FoaMES machine state -> ERPNext Workstation status.
WORKSTATION_STATUS_BY_STATE = {
	"Running": "Production",
	"Idle": "Idle",
	"Down": "Problem",
	"Setup": "Setup",
	"Unknown": "Off",
}
# The stop reasons ERPNext's Downtime Entry offers, and the one used when nothing else fits.
STOP_REASONS = (
	"Excessive machine set up time",
	"Unplanned machine maintenance",
	"On-machine press checks",
	"Machine operator errors",
	"Machine malfunction",
	"Electricity down",
	"Other",
)
DEFAULT_STOP_REASON = "Other"
# FoaMES Downtime Reason category -> ERPNext stop reason, when the reason's own title is not one.
STOP_REASON_BY_CATEGORY = {
	"Changeover": "Excessive machine set up time",
	"Breakdown": "Machine malfunction",
	"Planned": "Unplanned machine maintenance",
}
# The states ERPNext's Asset Repair knows; a Pending repair puts the Asset out of order.
REPAIR_STATUSES = ("Pending", "Completed", "Cancelled")
# The documents a Quality Inspection from the floor can be about, and the inspection type each
# gets unless the payload says otherwise (a Job Card is inspected in process, a Manufacture entry
# as the finished good comes in).
INSPECTION_REFERENCE_TYPES = ("Job Card", "Stock Entry")
INSPECTION_TYPES = ("Incoming", "Outgoing", "In Process")
INSPECTION_TYPE_BY_REFERENCE = {"Job Card": "In Process", "Stock Entry": "Incoming"}
READING_STATUSES = ("Accepted", "Rejected")
# ERPNext's Quality Inspection Reading has ten numeric reading columns.
MAX_READINGS_PER_SPECIFICATION = 10


@dataclass(frozen=True)
class Operation:
	label: str
	# Payload keys that must be present and non-empty.
	required: tuple[str, ...]
	# Payload keys the operation understands; anything else is rejected so typos surface early.
	optional: tuple[str, ...]
	# ERPNext DocType of the document the posting creates or changes.
	doctype: str
	# Kernel reference type of that document, if the kernel has one.
	reference_type: str | None = None
	# Whether the posting creates a new document (True) or changes an existing one (False).
	creates_document: bool = True


OPERATIONS: dict[str, Operation] = {
	"Material Transfer for Manufacture": Operation(
		label="Material Transfer for Manufacture",
		required=("work_order",),
		optional=("qty", "posting_date", "posting_time", "remarks", "submit"),
		doctype="Stock Entry",
		reference_type="Stock Movement",
	),
	"Manufacture": Operation(
		label="Manufacture",
		required=("work_order",),
		optional=("qty", "posting_date", "posting_time", "remarks", "submit", "batch_no", "serial_nos"),
		doctype="Stock Entry",
		reference_type="Stock Movement",
	),
	"Material Consumption for Manufacture": Operation(
		label="Material Consumption for Manufacture",
		required=("work_order",),
		optional=("qty", "posting_date", "posting_time", "remarks", "submit"),
		doctype="Stock Entry",
		reference_type="Stock Movement",
	),
	"Job Card Time Log": Operation(
		label="Job Card Time Log",
		required=("job_card",),
		optional=("start_time", "complete_time", "completed_qty", "employees", "submit"),
		doctype="Job Card",
		reference_type="Job Card",
		creates_document=False,
	),
	"Job Card Production Log": Operation(
		label="Job Card Production Log",
		required=("job_card", "from_time", "to_time"),
		optional=("completed_qty", "process_loss_qty", "run_intervals", "remarks", "submit"),
		doctype="Job Card",
		reference_type="Job Card",
		creates_document=False,
	),
	"Work Order Status": Operation(
		label="Work Order Status",
		required=("work_order", "status"),
		optional=(),
		doctype="Work Order",
		reference_type="Work Order",
		creates_document=False,
	),
	"Workstation Status": Operation(
		label="Workstation Status",
		required=("workstation", "status"),
		optional=(),
		doctype="Workstation",
		reference_type="Workstation",
		creates_document=False,
	),
	"Downtime Entry": Operation(
		label="Downtime Entry",
		required=("workstation", "from_time", "to_time"),
		optional=("operator", "stop_reason", "remarks", "downtime_record"),
		doctype="Downtime Entry",
	),
	"Asset Repair": Operation(
		label="Asset Repair",
		required=("asset", "failure_date"),
		optional=(
			"completion_date",
			"repair_status",
			"description",
			"actions_performed",
			"maintenance_work_order",
			"submit",
		),
		doctype="Asset Repair",
	),
	"Quality Inspection": Operation(
		label="Quality Inspection",
		required=("reference_type", "reference_name"),
		optional=(
			"readings",
			"measurements",
			"item_code",
			"inspection_type",
			"sample_size",
			"inspected_by",
			"template",
			"batch_no",
			"serial_no",
			"remarks",
			"submit",
		),
		doctype="Quality Inspection",
	),
}


def workstation_status_for(state: str | None) -> str:
	"""The ERPNext Workstation status that shows a machine state; anything unknown shows as Off."""
	return WORKSTATION_STATUS_BY_STATE.get(state or "", "Off")


def stop_reason_for(title: str | None, category: str | None, options: tuple[str, ...] = STOP_REASONS) -> str:
	"""The ERPNext stop reason for a FoaMES Downtime Reason: its title when that is one of ERPNext's
	reasons (so a site can match them one to one by naming), otherwise by category, otherwise Other.
	`options` are the reasons the installed ERPNext offers, so a mapping never names one it lacks."""
	if title and title.strip() in options:
		return title.strip()
	mapped = STOP_REASON_BY_CATEGORY.get(category or "")
	if mapped and mapped in options:
		return mapped
	return DEFAULT_STOP_REASON if DEFAULT_STOP_REASON in options else (options[-1] if options else "")


def downtime_marker(downtime_record: str) -> str:
	"""The marker that ties an ERPNext Downtime Entry to its FoaMES Downtime Record, whatever
	posting created or last changed it."""
	return marker(f"downtime-record:{downtime_record}")


def repair_marker(maintenance_work_order: str) -> str:
	"""The marker that ties an ERPNext Asset Repair to its FoaMES Maintenance Work Order, whatever
	posting created or last changed it."""
	return marker(f"maintenance-work-order:{maintenance_work_order}")


def marker(idempotency_key: str) -> str:
	"""A 23-character marker written into the remarks of every document FoaMES creates."""
	return MARKER_PREFIX + hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()[:16].upper()


def prepare(operation: Operation, payload: dict) -> dict:
	"""Check a payload against its operation and return a normalised copy.

	Raises ValueError with a message a person can act on. Quantities are coerced to float, the
	`submit` flag to bool, and a Work Order Status payload must name one of the allowed statuses.
	"""
	if not isinstance(payload, dict):
		raise ValueError(f"{operation.label} payload must be an object")
	missing = [name for name in operation.required if payload.get(name) in (None, "")]
	if missing:
		raise ValueError(f"{operation.label} needs {', '.join(missing)}")
	unknown = sorted(set(payload) - set(operation.required) - set(operation.optional))
	if unknown:
		raise ValueError(f"{operation.label} does not understand {', '.join(unknown)}")

	prepared = dict(payload)
	for name in ("qty", "completed_qty", "process_loss_qty"):
		if name in prepared and prepared[name] not in (None, ""):
			try:
				prepared[name] = float(prepared[name])
			except (TypeError, ValueError):
				raise ValueError(f"{name} must be a number")
			if prepared[name] < 0:
				raise ValueError(f"{name} cannot be negative")
	if "submit" in prepared:
		prepared["submit"] = _to_bool(prepared["submit"])
	if prepared.get("serial_nos") not in (None, ""):
		prepared["serial_nos"] = serial_number_list(prepared["serial_nos"])
		if len(set(prepared["serial_nos"])) != len(prepared["serial_nos"]):
			raise ValueError("serial_nos repeats a serial number")
		qty = prepared.get("qty")
		if qty is not None:
			if qty != int(qty):
				raise ValueError("serial_nos need a whole-number qty, one serial number per unit")
			if len(prepared["serial_nos"]) != int(qty):
				raise ValueError("serial_nos must name one serial number per unit of qty")
	elif "serial_nos" in prepared:
		del prepared["serial_nos"]
	if prepared.get("employees") not in (None, ""):
		prepared["employees"] = employee_rows(prepared["employees"])
	elif "employees" in prepared:
		del prepared["employees"]
	if "batch_no" in prepared:
		prepared["batch_no"] = str(prepared["batch_no"] or "").strip()
		if not prepared["batch_no"]:
			del prepared["batch_no"]
	if operation.label == "Job Card Time Log":
		_prepare_job_card_time_log(prepared)
	if operation.label == "Job Card Production Log":
		_prepare_job_card_production_log(prepared)
	if operation.label == "Work Order Status" and prepared["status"] not in WORK_ORDER_STATUSES:
		raise ValueError(f"Work Order Status must be one of {', '.join(WORK_ORDER_STATUSES)}")
	if operation.label == "Workstation Status" and prepared["status"] not in WORKSTATION_STATUSES:
		raise ValueError(f"Workstation Status must be one of {', '.join(WORKSTATION_STATUSES)}")
	if operation.label == "Downtime Entry" and str(prepared["from_time"]) >= str(prepared["to_time"]):
		raise ValueError("Downtime Entry needs from_time before to_time")
	if operation.label == "Asset Repair":
		_prepare_asset_repair(prepared)
	if operation.label == "Quality Inspection":
		_prepare_quality_inspection(prepared)
	return prepared


def _prepare_job_card_time_log(prepared: dict) -> None:
	if not (prepared.get("start_time") or prepared.get("complete_time")):
		raise ValueError("Job Card Time Log needs start_time, complete_time or both")


def _prepare_job_card_production_log(prepared: dict) -> None:
	if str(prepared["from_time"]) >= str(prepared["to_time"]):
		raise ValueError("Job Card Production Log needs from_time before to_time")
	intervals = prepared.get("run_intervals")
	if intervals not in (None, ""):
		if not isinstance(intervals, list) or any(
			not isinstance(pair, (list, tuple)) or len(pair) != 2 or str(pair[0]) >= str(pair[1])
			for pair in intervals
		):
			raise ValueError("run_intervals must be a list of [from, to] pairs with from before to")
		prepared["run_intervals"] = [[str(a), str(b)] for a, b in intervals]


def _prepare_asset_repair(prepared: dict) -> None:
	status = prepared.get("repair_status") or "Pending"
	if status not in REPAIR_STATUSES:
		raise ValueError(f"Asset Repair repair_status must be one of {', '.join(REPAIR_STATUSES)}")
	prepared["repair_status"] = status
	completion = prepared.get("completion_date")
	if status == "Completed" and completion in (None, ""):
		raise ValueError("Asset Repair needs completion_date when repair_status is Completed")
	if completion not in (None, "") and str(completion) < str(prepared["failure_date"]):
		raise ValueError("Asset Repair needs failure_date before completion_date")
	if prepared.get("submit") and status != "Completed":
		raise ValueError("Asset Repair can only be submitted when repair_status is Completed")


def _prepare_quality_inspection(prepared: dict) -> None:
	if prepared["reference_type"] not in INSPECTION_REFERENCE_TYPES:
		raise ValueError(
			f"Quality Inspection reference_type must be one of {', '.join(INSPECTION_REFERENCE_TYPES)}"
		)
	inspection_type = (
		prepared.get("inspection_type") or INSPECTION_TYPE_BY_REFERENCE[prepared["reference_type"]]
	)
	if inspection_type not in INSPECTION_TYPES:
		raise ValueError(f"inspection_type must be one of {', '.join(INSPECTION_TYPES)}")
	prepared["inspection_type"] = inspection_type
	if bool(prepared.get("readings")) == bool(prepared.get("measurements")):
		raise ValueError(
			"Quality Inspection needs readings, or measurements to read them from (not both)"
		)
	if prepared.get("measurements"):
		prepared["measurements"] = inspection_measurements(prepared["measurements"])
		prepared.pop("readings", None)
	else:
		prepared["readings"] = inspection_readings(prepared["readings"])
		prepared.pop("measurements", None)
	if prepared.get("sample_size") not in (None, ""):
		try:
			prepared["sample_size"] = float(prepared["sample_size"])
		except (TypeError, ValueError):
			raise ValueError("sample_size must be a number")
		if prepared["sample_size"] <= 0:
			raise ValueError("sample_size must be greater than zero")
	elif "sample_size" in prepared:
		del prepared["sample_size"]


def inspection_measurements(value) -> dict:
	"""Where a Quality Inspection's readings are read from when the posting is performed, not when
	it is queued, so measurements a gateway delivers late still count: `{"machine": <Machine>,
	"since": <time>, "until": <time>, "specifications": [<parameter>, ...]}` (the window is
	`since` inclusive to `until` exclusive; `specifications` is optional)."""
	if not isinstance(value, dict):
		raise ValueError("measurements must be a dict with machine, since and until")
	unknown = sorted(set(value) - {"machine", "since", "until", "specifications"})
	if unknown:
		raise ValueError(f"measurements has unknown keys: {', '.join(unknown)}")
	out = {}
	for key in ("machine", "since", "until"):
		if not isinstance(value.get(key), str) or not value[key].strip():
			raise ValueError(f"measurements needs {key}")
		out[key] = value[key].strip()
	if out["since"] >= out["until"]:
		raise ValueError("measurements needs since before until")
	if value.get("specifications") not in (None, []):
		names = value["specifications"]
		if not isinstance(names, list) or not all(isinstance(n, str) and n.strip() for n in names):
			raise ValueError("measurements.specifications must be a list of parameter names")
		out["specifications"] = list(dict.fromkeys(n.strip() for n in names))
	return out


def inspection_readings(value) -> list[dict]:
	"""The readings of a Quality Inspection in one shape: a list of
	`{"specification": <Quality Inspection Parameter>, "values": [numbers]}` for a numeric
	parameter (up to ten, the columns ERPNext has) or `{"specification": ..., "value": "text"}`
	for a non-numeric one, each optionally with `min_value`/`max_value` (acceptance limits for a
	parameter the template does not set them for) or a `status` (Accepted or Rejected, which makes
	the reading a manual one). `values` may also be given as a single number under `value`."""
	if not isinstance(value, (list, tuple)) or not value:
		raise ValueError("readings must be a list of {specification, values} objects")
	readings = []
	for entry in value:
		if not isinstance(entry, dict):
			raise ValueError("readings must be a list of {specification, values} objects")
		unknown = set(entry) - {"specification", "values", "value", "min_value", "max_value", "status"}
		if unknown:
			raise ValueError(f"reading does not understand {', '.join(sorted(unknown))}")
		specification = str(entry.get("specification") or "").strip()
		if not specification:
			raise ValueError("every reading needs a specification")
		reading: dict = {"specification": specification}
		values = entry.get("values")
		single = entry.get("value")
		if values is None and isinstance(single, (int, float)) and not isinstance(single, bool):
			values = [single]
		if values is not None:
			if not isinstance(values, (list, tuple)) or not values:
				raise ValueError(f"reading {specification}: values must be a non-empty list of numbers")
			if len(values) > MAX_READINGS_PER_SPECIFICATION:
				raise ValueError(
					f"reading {specification}: at most {MAX_READINGS_PER_SPECIFICATION} values per specification"
				)
			numbers = []
			for v in values:
				if isinstance(v, bool) or v is None:
					raise ValueError(f"reading {specification}: values must be numbers")
				try:
					numbers.append(float(v))
				except (TypeError, ValueError):
					raise ValueError(f"reading {specification}: values must be numbers")
			reading["values"] = numbers
		elif single not in (None, ""):
			reading["value"] = str(single).strip()
		else:
			raise ValueError(f"reading {specification} needs values (numbers) or a value (text)")
		for bound in ("min_value", "max_value"):
			if entry.get(bound) not in (None, ""):
				try:
					reading[bound] = float(entry[bound])
				except (TypeError, ValueError):
					raise ValueError(f"reading {specification}: {bound} must be a number")
		if "min_value" in reading and "max_value" in reading and reading["min_value"] > reading["max_value"]:
			raise ValueError(f"reading {specification}: min_value is above max_value")
		if entry.get("status") not in (None, ""):
			if entry["status"] not in READING_STATUSES:
				raise ValueError(f"reading {specification}: status must be Accepted or Rejected")
			reading["status"] = entry["status"]
		readings.append(reading)
	return readings


def employee_rows(value) -> list[dict]:
	"""The operators of a time log in the shape ERPNext's `make_time_log` takes: a list of
	`{"employee": <Employee>}` rows, from that, from a list of Employee ids, or from text separated
	by commas or newlines."""
	if isinstance(value, str):
		value = [part.strip() for part in value.replace(",", "\n").split("\n") if part.strip()]
	if not isinstance(value, (list, tuple)) or not value:
		raise ValueError("employees must be a list of Employee ids")
	rows = []
	for entry in value:
		if isinstance(entry, dict):
			employee = str(entry.get("employee") or "").strip()
		else:
			employee = str(entry or "").strip()
		if not employee:
			raise ValueError("employees must be a list of Employee ids")
		rows.append({"employee": employee})
	return rows


def serial_number_list(value) -> list[str]:
	"""Serial numbers as a list of strings, from a list or from text separated by newlines or
	commas (the way ERPNext's own serial number fields take them)."""
	if isinstance(value, str):
		parts = value.replace(",", "\n").split("\n")
	elif isinstance(value, (list, tuple)):
		if any(v is None or isinstance(v, bool) or not isinstance(v, (str, int)) for v in value):
			raise ValueError("serial_nos must be a list of serial numbers")
		parts = [str(v) for v in value]
	else:
		raise ValueError("serial_nos must be a list of serial numbers")
	serials = [part.strip() for part in parts if part and part.strip()]
	if not serials:
		raise ValueError("serial_nos must name at least one serial number")
	return serials


def _to_bool(value) -> bool:
	if isinstance(value, str):
		return value.strip().lower() in ("1", "true", "yes", "y")
	return bool(value)


# Exception class names (anywhere in the class hierarchy) that mean "try again later": lock and
# timing conflicts inside the database, and connection trouble from the driver.
TRANSIENT_ERRORS = frozenset(
	{
		"QueryDeadlockError",
		"QueryTimeoutError",
		"TimestampMismatchError",
		"DocumentLockedError",
		"RetryBackgroundJobError",
		"OperationalError",
		"InterfaceError",
		"InternalError",
	}
)
# Exception class names that mean ERPNext (or the payload) rejected the posting for good. A person
# has to change the payload or the ERPNext record before it is sent again.
REJECTION_ERRORS = frozenset(
	{
		"ValidationError",
		"PermissionError",
		"DoesNotExistError",
		"ValueError",
		"TypeError",
		"KeyError",
		"AttributeError",
	}
)


def classify(type_names: tuple[str, ...]) -> str:
	"""Retry or Failed, from the names of an exception's class and its bases.

	Transient names win over rejection names, because Frappe derives some of its lock errors from
	ValidationError. Anything unknown is retried, with the attempt cap as the backstop.
	"""
	names = set(type_names)
	if names & TRANSIENT_ERRORS:
		return "Retry"
	if names & REJECTION_ERRORS:
		return "Failed"
	return "Retry"


def error_types(error: BaseException) -> tuple[str, ...]:
	return tuple(cls.__name__ for cls in type(error).__mro__)


def retry_delay(attempts: int) -> int:
	"""Seconds to wait after the given number of failed attempts: 1, 2, 4 ... minutes, capped at 6 h."""
	return min(BASE_DELAY_SECONDS * 2 ** max(attempts - 1, 0), MAX_DELAY_SECONDS)


def give_up(attempts: int) -> bool:
	return attempts >= MAX_ATTEMPTS
