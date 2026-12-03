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

"""Starting acceptance criteria for installation qualification (IQ) of the infrastructure around
production: IT and network racks, storage racking, HVAC, cooling, structured cabling and the
network. No Frappe dependency.

Each template is a list of criterion rows for a Validation Protocol. They are a starting point drawn
from public standards and common commissioning practice, not a complete or site-approved protocol:
the people who own the protocol edit, add and remove rows before approving it, and set the limits
their design states. The standards named in a row's method are where to look for the detail:

- ANSI/TIA-942 (data centre infrastructure), ANSI/TIA-568 and ISO/IEC 11801 (cabling and its
  testing), ANSI/TIA-569 (pathways and spaces), ANSI/TIA-606 (labelling and administration),
  ANSI/TIA-607 (bonding and grounding);
- EN 15635 and the RMI/ANSI MH16.1 specification (use and inspection of storage racking);
- ASHRAE thermal guidelines for data processing environments, ISO 14644 (cleanrooms), ISO 16890 and
  EN 1822 (filters), the national testing, adjusting and balancing (TAB) procedures;
- IEC 62443-3-2 (zones and conduits) and IEC 62443-3-3 (system security requirements).
"""

from __future__ import annotations


def _row(criterion, method, check_type="Pass/Fail", critical=0, evidence=0, **values):
	return {
		"criterion": criterion,
		"check_type": check_type,
		"critical": critical,
		"evidence_required": evidence,
		"method": method,
		"source": "Manual",
		**values,
	}


TEMPLATES: dict[str, dict] = {
	"IT and network rack": {
		"subject": "Topology Asset (a rack or cabinet) or Other System",
		"rows": [
			_row("Rack identified and labelled", "Label matches the site register and drawings (TIA-606)"),
			_row(
				"Installed per the rack elevation drawing",
				"Every device sits in the U positions the elevation shows; record differences",
				evidence=1,
			),
			_row("Anchored or braced as specified", "Floor fixings or seismic bracing per the design"),
			_row(
				"Bonded to the telecommunications grounding system",
				"Bonding conductor connected and tested (TIA-607)",
				critical=1,
				evidence=1,
			),
			_row(
				"Power from two independent feeds where specified",
				"A and B PDUs on separate UPS or distribution circuits; label both",
				critical=1,
			),
			_row(
				"PDU load per phase",
				"Measured load as a percentage of the PDU rating",
				check_type="Numeric Range",
				limits="Upper Only",
				upper_limit=80,
				units="%",
			),
			_row(
				"Front clearance",
				"Clear working space in front of the rack (TIA-942 recommends at least 1 m)",
				check_type="Numeric Range",
				limits="Lower Only",
				lower_limit=1.0,
				units="m",
			),
			_row(
				"Blanking panels and airflow direction", "Unused U positions blanked; front-to-back airflow"
			),
			_row("Cable management and bend radius", "Cables dressed in managers; no tight bends (TIA-568)"),
			_row("Rack doors lock and access is controlled", "Keys or electronic access recorded"),
		],
	},
	"Storage racking": {
		"subject": "Facility Asset",
		"rows": [
			_row(
				"Installed per the approved layout and load design",
				"Bay layout, beam levels and frame types match the drawing",
				evidence=1,
			),
			_row(
				"Load notices displayed",
				"Each run shows maximum unit and bay loads and beam levels (EN 15635, RMI MH16.1)",
				critical=1,
			),
			_row("Base plates anchored", "Every upright fixed to the floor as specified"),
			_row("Beam connector locks fitted", "Safety locks in every beam connector"),
			_row(
				"Upright and end-of-aisle protection fitted", "Column guards and end barriers where specified"
			),
			_row(
				"Uprights plumb within the manufacturer's tolerance",
				"Measure out-of-plumb and compare with the supplier's installation tolerance",
				evidence=1,
			),
			_row(
				"Initial inspection by a competent person",
				"Inspection report with no red-risk damage before loading",
				critical=1,
				evidence=1,
			),
		],
	},
	"HVAC": {
		"subject": "Facility Asset (air handler, rooftop unit, fan coil)",
		"rows": [
			_row(
				"Equipment matches the approved design",
				"Model, capacity and options match the submittal; nameplate data recorded",
				evidence=1,
			),
			_row("Installed per drawings with access for maintenance", "Walk down against the drawings"),
			_row(
				"Filters of the specified class installed",
				"Filter class per ISO 16890 or EN 1822 matches the design; seals intact",
				critical=1,
			),
			_row("Ductwork leakage tested", "Leakage test report against the design class", evidence=1),
			_row(
				"Air balance (TAB) report accepted",
				"Measured airflows and air changes per room within the design tolerance",
				critical=1,
				evidence=1,
			),
			_row(
				"Room pressure cascade as designed",
				"Differential pressures between rooms in the designed direction and range (ISO 14644 where classified)",
			),
			_row(
				"Control points mapped and reading in FoaMES",
				"Each design point exists as a Building Point and reports Good-quality readings",
			),
			_row(
				"Critical sensors calibrated",
				"Calibration certificates for temperature, humidity and pressure sensors",
				evidence=1,
			),
			_row(
				"Utilities connected", "Power, chilled or hot water, condensate drain connected and labelled"
			),
		],
	},
	"Cooling": {
		"subject": "Facility Asset (chiller, cooling tower, CRAC or in-row unit)",
		"rows": [
			_row(
				"Equipment matches the approved design",
				"Model and capacity match; nameplate data recorded",
				evidence=1,
			),
			_row(
				"Refrigerant type and charge per nameplate, leak tested",
				"Leak test record from a certified technician",
				critical=1,
				evidence=1,
			),
			_row(
				"Water loop flushed, filled and treated",
				"Flushing and water treatment records",
				evidence=1,
			),
			_row("Pumps and fans rotate correctly", "Bump test of each motor"),
			_row("Redundancy as designed", "N+1 or 2N units installed and able to carry the load alone"),
			_row(
				"Alarms report to the BMS",
				"Each unit's alarm and status points exist as Building Points and change state when tested",
			),
			_row(
				"Supply or inlet air temperature",
				"At the served equipment; ASHRAE recommends 18 to 27 degC at server inlets",
				check_type="Numeric Range",
				limits="Lower and Upper",
				lower_limit=18,
				upper_limit=27,
				units="degC",
			),
		],
	},
	"Structured cabling": {
		"subject": "Topology Asset or Other System (a cabling installation)",
		"rows": [
			_row(
				"As-built cable schedule matches the installation",
				"Every cable in the schedule found, and no unrecorded cable",
				evidence=1,
			),
			_row(
				"Both ends, panels and outlets labelled",
				"Identifiers per the site's administration scheme (TIA-606)",
			),
			_row(
				"Copper permanent links certified",
				"Field tester report for every link, all Pass at the specified category (TIA-568, ISO/IEC 11801)",
				critical=1,
				evidence=1,
			),
			_row(
				"Fibre links within loss budget",
				"Tier 1 loss test of every fibre against the calculated budget",
				critical=1,
				evidence=1,
			),
			_row(
				"Separation from power and bend radius",
				"Pathways keep the separation and bend radius required (TIA-569)",
			),
			_row("Patch panel port map recorded", "Port map attached or held in the topology"),
			_row("Bonding of cable trays and racks", "Continuity of the bonding network (TIA-607)"),
		],
	},
	"Network and industrial protocols": {
		"subject": "Topology Asset (network device or host) or Other System (a network segment)",
		"rows": [
			_row(
				"Network devices in the register",
				"Model, serial and firmware of every switch, router and firewall recorded",
				evidence=1,
			),
			_row("Firmware at the approved version", "Compare with the approved baseline"),
			_row(
				"Default passwords changed and unused services disabled",
				"Checked on every device (IEC 62443-3-3 SR 1.5, SR 7.7)",
				critical=1,
			),
			_row("Addressing and VLANs per the design", "IP plan and VLAN assignments match the design"),
			_row(
				"Zones and conduits as designed",
				"Segmentation and the traffic allowed between zones match the zone and conduit drawing (IEC 62443-3-2)",
				critical=1,
				evidence=1,
			),
			_row(
				"Firewall rules match the approved list, default deny",
				"Export of the rule set compared with the approved list",
				critical=1,
				evidence=1,
			),
			_row(
				"Industrial protocol endpoints recorded and reachable read-only",
				"OPC UA endpoints and security modes, MQTT broker and TLS, BACnet and Modbus addresses; FoaMES reads each",
			),
			_row(
				"Time synchronisation", "NTP or PTP configured and every device within the site's tolerance"
			),
			_row(
				"Configuration backups taken", "Backup of each device's configuration stored and restorable"
			),
		],
	},
}


def template_names() -> list[str]:
	return sorted(TEMPLATES)


def template_rows(name: str) -> list[dict]:
	"""Copies of a template's criterion rows."""
	if name not in TEMPLATES:
		raise ValueError(f"unknown template {name!r}; use one of {', '.join(template_names())}")
	return [dict(row) for row in TEMPLATES[name]["rows"]]
