<!-- Copyright 2026 CLR Technologies Inc. -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Agricultural records and Frappe Agriculture

FoaMES records the land side of a process with the same records it uses on a plant floor. A plot is a Facility Zone with its boundary drawn on a map. A crop season is a **Crop Season** on those plots, whose dated tasks run as work instructions. A lab result is a measurement against the season lot, and a weather station is a building point. The [coffee example](../examples/coffee/README.md) follows one fictional lot from land to cup this way.

Everything here lives in the **FoaMES Agriculture** module (`foames/foames_agriculture`), with the pure rules in `geo.py` (boundaries, areas, which plot holds a point) and `crops.py` (the schedule, task status and findings).

## Plots and boundaries

Give each farm a Facility Zone tree: a **Site** for the farm, **Field** zones under it and **Plot** zones under those. Draw a zone's **Boundary** on its map; FoaMES stores it as GeoJSON and calculates **Boundary Area (ha)** on save. Polygons with holes, several polygons and drawn circles all count. A zone without a boundary takes its area from **Floor Area (m²)**.

`foames.foames_agriculture.seasons.locate_plot` takes a longitude and latitude and returns the zones whose boundary holds that point, smallest first, so the first answer is the plot a soil sample, scouting note or sensor reading belongs to.

## Crop plans

A **Crop Plan** is the template for a crop: common name, variety, cycle (annual, biennial, perennial), **Season Length (days)**, row and plant spacing, and the ERP item the harvest is received as (an External Reference). Its **Tasks** each run from a start day to an end day of the season, where day 1 is the season's start date, and each can name the [Work Instruction](work-instructions.md) that carries it out: soil preparation, planting, scouting, fertilizing, harvest. FoaMES refuses a plan whose tasks start before day 1, end before they start or run past the season's length.

## Crop seasons

A **Crop Season** applies a plan from a **Start Date** to one or more plots:

- **Dates.** The end date is the start date plus the season length. On save the season lists the plan's tasks with their planned start and end dates. A new start date moves the end date and every task that has not started by the same number of days; started tasks keep their dates, and the plan stays fixed once any task has started.
- **Plots.** Each plot row takes its area from the plot's boundary, and the season shows the planted area in hectares, with the planted quantity and unit per plot.
- **Season lot.** The **Season Lot** (the season's name unless you set one) is the season's own lot identity, unique across seasons: send lab results and field measurements with it as their `unit_id`, and use it as the parent of the harvest lots.
- **Running tasks.** `foames.foames_agriculture.seasons.start_task` starts the Released revision of a task's work instruction as a [Work Instruction Run](work-instructions.md) and links it to the task, so a season planned on an earlier revision runs the revision in use on the day. Starting one needs read on the season and create on Work Instruction Run, so operators start field work the same way they start floor work. Each task's status follows its run (In Progress, Done when the run completes, Stopped when it is aborted), and a Planned season becomes Active when its first task starts. A Stopped task starts again with a new run and stays on the overdue list until its work is done. A started task keeps its place, name, dates and run on the season, and the season keeps the length it was planned with when the crop plan changes later. People mark a season Completed or Cancelled.
- **Daily check.** `foames.foames_agriculture.tasks.check_crop_seasons` raises [Agent Suggestions](machine-data.md) for a task still open past its planned end, for a Planned season whose first task is due, and for an Active season past its end date with every task finished. People decide what happens next.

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

Each row names an Agriculture DocType and the FoaMES record that carries the same evidence. Child tables travel with their parent. ERP records the Agriculture app creates or links (Item, Warehouse) stay in the ERP and reach FoaMES through [External Reference](adapters.md) and the adapters; the season's own task schedule takes the place of Agriculture's ERP Project and Tasks.

| Agriculture DocType | What it records | FoaMES record |
| --- | --- | --- |
| Location (Frappe core, via Linked Location) | A plot and its map geometry | Facility Zone of type Field or Plot in a site → field → plot tree, with its **Boundary** and **Boundary Area (ha)** |
| Crop | A crop's spacing, period, planting and yield units, produce and by-products | **Crop Plan**, with the produce as an External Reference |
| Agriculture Task | Day-offset tasks in a crop's plan | **Crop Plan Task**, each carried out by a [Work Instruction](work-instructions.md) |
| Crop Cycle | One season of a crop on linked plots, with its project | **Crop Season**, its Season Lot as the parent of harvest lots, its tasks run as Work Instruction Runs, and a [Process Event Log](process-mining.md) case |
| Linked Location, Linked Soil Analysis, Linked Plant Analysis, Linked Soil Texture | Links from a crop cycle to plots and analyses | **Crop Season Plot** rows, and the Season Lot as the measurement's `unit_id` |
| Soil Analysis, Soil Texture, Plant Analysis, Water Analysis | A sampled lab result at a location and time | Measurement events (`event_type` Measurement, one `measurement_name` per criterion, `unit_type` Lot) charted with [SPC](spc.md); the lab instrument as a Measuring Instrument with its [Calibration Record](calibration.md) |
| Soil Analysis Criteria, Soil Texture Criteria, Plant Analysis Criteria, Water Analysis Criteria, Agriculture Analysis Criteria | The parameters and ranges a result is judged against | Measurement names and limits |
| Weather, Weather Parameter | Weather observations for a location | [Building Point Readings](building-management.md) from a weather-station Facility Asset |
| Disease, Detected Disease | A disease library with treatment tasks, and a finding on a crop cycle | A scouting finding as an [Agent Suggestion](machine-data.md) for a person to review, a [Deviation](deviations.md) where it affects a lot, and the treatment as a task on the Crop Season run with its Work Instruction |
| Fertilizer, Fertilizer Content | A fertilizer item and its nutrient content | Item identity through External Reference, nutrient content on the ERP item, each application captured as a Work Instruction Run with quantity and lot |

## Bringing Agriculture data forward

A site moving from Agriculture keeps its Agriculture records as the historical source and creates FoaMES records for new work:

1. Create the Facility Zone tree for each farm, field and plot, and copy each Location's map outline into the zone's **Boundary**.
2. Create a Crop Plan for each Crop, with its tasks and the work instructions that carry them out, and register the produce as an External Reference in the ERP adapter you use.
3. Start each new season as a Crop Season on its plots.
4. Send each new soil, plant, water or weather result as a measurement or building point reading, with the Season Lot or plot as its unit.

The coffee example's land, nursery, cultivation and harvest stages cite Agriculture as the source of this crosswalk.
