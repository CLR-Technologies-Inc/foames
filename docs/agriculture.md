<!-- Copyright 2026 CLR Technologies Inc. -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Agricultural records and Frappe Agriculture

FoaMES records the land side of a process with the same records it uses on a plant floor: a plot is a Facility Zone, a crop season is a set of lots and work-instruction runs, a lab result is a measurement, and a weather station is a building point. The [coffee example](../examples/coffee/README.md) follows one fictional lot from land to cup this way.

Frappe's own [Agriculture](https://github.com/frappe/agriculture) app is the earlier Frappe design for farm records. This page credits it, records where it came from, and maps each of its record types to the FoaMES record that carries the same evidence, so a site that has Agriculture data can bring it forward and a reader can follow the lineage of the ideas.

## Provenance

| Item | Value |
| --- | --- |
| Project | [frappe/agriculture](https://github.com/frappe/agriculture), "Agriculture Domain for ERPNext" |
| Copyright | Copyright (c) 2017, Frappe Technologies Pvt. Ltd. and contributors (the header on its source files) |
| Licence | GNU GPL v3 (`license.txt`, added when the app was created). The app's `hooks.py` still carries the `app_license = "MIT"` value from Frappe's app template; FoaMES treats the app as GPL-3.0, the licence of its `license.txt` and of ERPNext, where the code was written. |
| Origin | Written inside ERPNext as its Agriculture domain (documented in the ERPNext v12 and v13 user manuals). On 24 December 2021 Frappe moved those files into the separate `frappe/agriculture` app, keeping their ERPNext commit history, as ERPNext split its domains into apps. |
| Last change | 26 May 2025 (merge of frappe/agriculture#40, role and permission setup) on branch `develop`; no tagged releases |
| Requirements | Needs ERPNext (`required_apps = ["erpnext"]`); packaged with `setup.py` |
| Status | Listed as Unmaintained on [Frappe Gems](https://frappegems.com/gems/apps/frappe/agriculture) (checked 19 December 2026) |

The record design (crops, crop cycles, located plots, soil, plant and water analyses against criteria, weather, diseases and fertilizers) is Frappe's work and its contributors'. FoaMES credits it in [NOTICE](../NOTICE) and in [licensing](licensing.md).

## How FoaMES uses it

FoaMES learns from the Agriculture app's published record names and fields and writes its own implementation. FoaMES contains none of its code and bundles none of its documentation.

- **Copying.** Agriculture is GPL-3.0, so its code stays in its own repository. Contributions that copy Agriculture code, like contributions that copy ERPNext code, are declined ([licensing](licensing.md#erpnext-gpl-30)).
- **Running together.** A site may install Agriculture, ERPNext and FoaMES side by side. FoaMES reads Agriculture records at run time through Frappe's API, the same way the ERPNext adapter reads ERPNext, and keeps no Link fields to Agriculture DocTypes. Running them together on your own site keeps each one under its own licence.
- **Distributing together.** An image or installer that ships Agriculture with FoaMES is a combined work under GPL-3.0, which Apache-2.0 allows. Include Agriculture's licence and source with it.
- **Versions.** Agriculture's `develop` branch was last updated for older Frappe and ERPNext releases. A current Frappe v15 or v16 site needs the app's pending compatibility fixes before it installs; FoaMES needs none of them.

## Record crosswalk

Each row names an Agriculture DocType and the FoaMES record that carries the same evidence. Child tables travel with their parent. ERP records the Agriculture app creates or links (Item, Project, Task, Location, Warehouse) stay in the ERP and reach FoaMES through [External Reference](adapters.md) and the adapters.

| Agriculture DocType | What it records | FoaMES record |
| --- | --- | --- |
| Location (Frappe core, via Linked Location) | A plot and its map geometry | [Facility Zone](building-management.md) with `zone_type` Outdoor in a site → field → row tree, area in `floor_area`; geometry stays on the Location |
| Crop | A crop's spacing, period, planting and yield units, produce and by-products | Item identities through External Reference; the crop's task plan as a [Work Instruction](work-instructions.md) |
| Agriculture Task | Day-offset tasks in a crop's plan | Work Instruction steps |
| Crop Cycle | One season of a crop on linked plots, with its project | A lot whose genealogy runs plot → planting cohort → harvest lot, its [Work Instruction Runs](work-instructions.md) and a [Process Event Log](process-mining.md) case |
| Linked Location, Linked Soil Analysis, Linked Plant Analysis, Linked Soil Texture | Links from a crop cycle to plots and analyses | Parent links on the lot trace and the measurement's `unit_id` |
| Soil Analysis, Soil Texture, Plant Analysis, Water Analysis | A sampled lab result at a location and time | Measurement events (`event_type` Measurement, one `measurement_name` per criterion, `unit_type` Lot) charted with [SPC](spc.md); the lab instrument as a Measuring Instrument with its [Calibration Record](calibration.md) |
| Soil Analysis Criteria, Soil Texture Criteria, Plant Analysis Criteria, Water Analysis Criteria, Agriculture Analysis Criteria | The parameters and ranges a result is judged against | Measurement names and limits |
| Weather, Weather Parameter | Weather observations for a location | [Building Point Readings](building-management.md) from a weather-station Facility Asset |
| Disease, Detected Disease | A disease library with treatment tasks, and a finding on a crop cycle | A scouting finding as an [Agent Suggestion](machine-data.md) for a person to review, a [Deviation](deviations.md) where it affects a lot, and the treatment as a Work Instruction Run |
| Fertilizer, Fertilizer Content | A fertilizer item and its nutrient content | Item identity through External Reference, nutrient content on the ERP item, each application captured as a Work Instruction Run with quantity and lot |

## Bringing Agriculture data forward

A site moving from Agriculture keeps its Agriculture records as the historical source and creates FoaMES records for new work:

1. Create the Facility Zone tree for each farm, field and row, and note the Location name in each zone's description.
2. Register the crop produce, fertilizers and other items as External References in the ERP adapter you use.
3. Turn each crop's task plan into a Work Instruction and release it through the normal review.
4. Send each new soil, plant, water or weather result as a measurement or building point reading, with the sample's lot or plot as its unit.

The coffee example's land, nursery, cultivation and harvest stages cite Agriculture as the source of this crosswalk.
