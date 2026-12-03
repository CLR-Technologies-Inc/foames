# Equipment register, calibration and cable schedule

Installation qualification starts from knowing what is installed. FoaMES keeps the make, model,
serial number and firmware of each machine, lists every kind of equipment it knows in one
**Equipment Register**, keeps a calibration register for the instruments whose readings decide
quality, and holds a cable schedule for the cabling that connects it all.

This follows known practice: ISO 9001 clause 7.1.5 (monitoring and measuring resources), ISO 10012
(measurement management systems), ISO/IEC 17025 (calibration laboratories), 21 CFR 211.68 and
820.72, EU GMP Chapter 3, and for cabling ANSI/TIA-606 (administration) and the test limits of
ANSI/TIA-568 and ISO/IEC 11801.

## The equipment register

A Machine has an **Equipment Register** section: Manufacturer, Model, Serial Number, Firmware or
Software Version and Installed On. Facility Assets already carry manufacturer, model and serial.

The **Equipment Register** report lists, with the same columns:

| Kind | From |
| --- | --- |
| Machine | Machines, with where each qualification stands (for example `IQ Qualified, OQ Due Soon`) |
| Facility Asset | The [BMS](building-management.md) register |
| P&ID Equipment | Enabled [P&ID](pid.md) components of type Equipment |
| Measuring Instrument | The calibration register, with calibration status and due date |
| Topology Asset | Physical hosts, network devices and equipment in the [topology graph](topology.md) |

**Missing** names what a machine, facility asset or instrument lacks of make, model and serial
number; tick **Missing Make, Model or Serial** to list only those, and complete them before IQ. Each
reader sees only the records they may read.

## Calibration

A **Measuring Instrument** has an ID (its tag, such as `TT-101`), a description and type, whether
it is **Critical** (its readings decide product quality or safety), where it is (a Machine, Facility
Asset, P&ID tag or a location), make, model and serial, its range and unit, its **Tolerance** and
**Tolerance Type** (Absolute in the unit, Percent of Span, or Percent of Reading), the calibration
interval in days (365 by default) and the provider.

A **Calibration Record** is one calibration: when, by whom (a person or a laboratory, with the
certificate number and file), the reference standard and its traceability, the conditions, and one
row per point with the reference value, the reading **As Found** (before any adjustment) and, if the
instrument was adjusted, **As Left**. Each point is judged against the tolerance (copied from the
instrument unless the record sets its own), and the record's result is:

| Result | When |
| --- | --- |
| In Tolerance | Every point within tolerance as found |
| Adjusted to Tolerance | Some point out as found, every point within tolerance as left |
| Failed | Some point still out of tolerance as left |
| Incomplete | A point has no as-found reading; the record cannot be submitted |

Submitting the record sets the instrument's last calibration, result and next due date (the
calibration date plus the interval). A record dated before the instrument's latest calibration is
kept but does not move the instrument back.

When an instrument was out of tolerance **as found**, it may have measured wrongly since its last
good calibration. The record then asks for an **Impact Assessment** of what it measured in that time,
which can be written after submission; FoaMES records who wrote it and when. Raise a deviation where
your quality system calls for one and note it in **Deviation**.

The instrument's **Calibration Status** is Not Calibrated, Calibrated, Due Soon (within 14 days),
Overdue, Out of Tolerance (its last calibration failed as left) or Out of Service.

## Suggestions

Once a day `foames.foames_mes.tasks.check_calibrations` refreshes every instrument's status and
raises Agent Suggestions (category Quality):

| Rule key | Severity | When |
| --- | --- | --- |
| `calibration:overdue:<instrument>` | Critical for a critical instrument, else Warning | Past its due date |
| `calibration:due:<instrument>` | Info | Due within 14 days |
| `calibration:out-of-tolerance:<instrument>` | Critical for a critical instrument, else Warning | Its last calibration failed as left |
| `calibration:never:<instrument>` | Warning | A critical instrument with no calibration |
| `calibration:impact:<record>` | Warning | An as-found failure with no impact assessment yet |

## Cable schedule

A **Cable Run** is one cable: its ID, type (copper category, fibre grade, industrial Ethernet,
fieldbus, instrument, control, power), status, length and pathway, both ends with their location,
port and optionally the [topology](topology.md) asset there, and its certification test (result,
date, the standard or loss budget used, and the tester's report). Together they are the as-built
cable schedule an IQ of structured cabling checks against.

## Code

| Module | Holds |
| --- | --- |
| `foames/foames_mes/calibration.py` | The rules, with no Frappe dependency: tolerance, point judgement, record result, due dates, instrument status, findings, register rows |
| `foames/foames_mes/doctype/measuring_instrument/`, `calibration_record/`, `calibration_point/`, `cable_run/` | The DocTypes |
| `foames/foames_mes/report/equipment_register/` | The Equipment Register report |
| `foames/foames_mes/tasks.py` | `check_calibrations`, the daily check |
