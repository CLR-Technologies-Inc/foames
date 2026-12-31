<!-- Copyright 2026 CLR Technologies Inc. -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Agricultural records and Frappe Agriculture

FoaMES records the land side of a process with the same records it uses on a plant floor. A plot is a Facility Zone with its boundary drawn on a map. A crop season is a **Crop Season** on those plots, whose dated tasks run as work instructions. A lab result is a measurement against the season lot, and a weather station is a building point. Livestock graze and are housed on zones of the same tree, eat forage cut from the plots and return manure to them, and each of those movements is a **Farm Transfer** between lots. The [coffee example](../examples/coffee/README.md) follows one fictional lot from land to cup this way.

Everything here lives in the **FoaMES Agriculture** module (`foames/foames_agriculture`), with the pure rules in `geo.py` (boundaries, areas, which plot holds a point), `crops.py` (the schedule, task status and findings), `livestock.py` (head counts, livestock units, placements, stocking rates and findings), `cycle.py` (feed and manure transfers, their lots and totals), `safety.py` (input application holds, withdrawal dates and water results) and `eudr.py` (plot geolocation and lot readiness for the EU Deforestation Regulation).

## Plots and boundaries

Give each farm a Facility Zone tree: a **Site** for the farm, **Field** zones under it and **Plot** zones under those. **Pasture** zones hold dedicated grazing land and **Animal Housing** zones hold sheds, kraals, coops and zero-grazing units, and **Water Source** zones hold wells, springs, ponds and intakes. Draw a zone's **Boundary** on its map; FoaMES stores it as GeoJSON and calculates **Boundary Area (ha)** on save. Polygons with holes, several polygons and drawn circles all count. A zone without a boundary takes its area from **Floor Area (m²)**.

`foames.foames_agriculture.seasons.locate_plot` takes a longitude and latitude and returns the zones whose boundary holds that point, smallest first, so the first answer is the plot a soil sample, scouting note or sensor reading belongs to.

## Crop plans

A **Crop Plan** is the template for a crop: common name, variety, **Use** (Harvest, Forage, Shade or Cover), cycle (annual, biennial, perennial), **Season Length (days)**, row and plant spacing, and the ERP item the harvest is received as (an External Reference). Its **Tasks** each run from a start day to an end day of the season, where day 1 is the season's start date, and each can name the [Work Instruction](work-instructions.md) that carries it out: soil preparation, planting, scouting, fertilizing, harvest. FoaMES refuses a plan whose tasks start before day 1, end before they start or run past the season's length.

**Raw Manure Interval (days)** sets how long raw manure needs between application and the season's end, which is its harvest. A Farm Transfer of raw manure onto the season inside that interval shows a warning on save, so the person composts it, spreads it on another plot or moves the harvest. Local food-safety rules and certification schemes set the number; the USDA National Organic Program, for example, uses 120 days for crops whose edible part touches the soil and 90 days for other crops.

## Crop seasons

A **Crop Season** applies a plan from a **Start Date** to one or more plots:

- **Dates.** The end date is the start date plus the season length. On save the season lists the plan's tasks with their planned start and end dates. A new start date moves the end date and every task that has not started by the same number of days; started tasks keep their dates, and the plan stays fixed once any task has started.
- **Plots.** Each plot row takes its area from the plot's boundary, and the season shows the planted area in hectares, with the planted quantity and unit per plot.
- **Season lot.** The **Season Lot** (the season's name unless you set one) is the season's own lot identity, unique across seasons: send lab results and field measurements with it as their `unit_id`, and use it as the parent of the harvest lots.
- **Running tasks.** `foames.foames_agriculture.seasons.start_task` starts the Released revision of a task's work instruction as a [Work Instruction Run](work-instructions.md) and links it to the task, so a season planned on an earlier revision runs the revision in use on the day. Starting one needs read on the season and create on Work Instruction Run, so operators start field work the same way they start floor work. Each task's status follows its run (In Progress, Done when the run completes, Stopped when it is aborted), and a Planned season becomes Active when its first task starts. A Stopped task starts again with a new run and stays on the overdue list until its work is done. A started task keeps its place, name, dates and run on the season, and the season keeps the length it was planned with when the crop plan changes later. People mark a season Completed or Cancelled.
- **Daily check.** `foames.foames_agriculture.tasks.check_crop_seasons` raises [Agent Suggestions](machine-data.md) for a task still open past its planned end, for a Planned season whose first task is due, and for an Active season past its end date with every task finished. People decide what happens next.

## Intercropping: forage, shade and cover

Several seasons can share one plot, so a coffee season and the forage, shade or cover crop grown between its rows each keep their own plan, tasks and season lot on the same Facility Zone. A forage season (a plan whose Use is Forage, such as Napier grass or a legume planted between coffee rows) is the farm's own feed source. Crop Season shows the plan's Use, so a list of forage seasons is one filter away.

## Livestock

A **Livestock Group** is a herd, a flock or a single animal:

- **Species, breed and purpose.** Purpose is Dairy, Meat, Eggs, Breeding, Draught, Manure or Mixed. **Produce** names the ERP item its milk, eggs, meat or manure is received as (an External Reference).
- **Animals.** Each row carries a tag, name, sex, birth date, dam and sire tags, status (Active, Sold, Died, Slaughtered, Moved Out) and **Withdrawal Until**, the date until which milk, eggs and meat from a treated animal stay out of food. An active tag belongs to one group at a time: mark an animal Moved Out in its old group before it joins another. A flock without tags enters its **Head Count** directly; a group that lists its animals counts the Active ones.
- **Livestock units.** **TLU per Head** takes the Tropical Livestock Unit factor for the species (one TLU is an animal of 250 kg live weight; cattle 0.7, camels 1.0, horses 0.8, mules 0.7, donkeys 0.5, pigs 0.2, sheep and goats 0.1, poultry 0.01, after Jahnke, 1982), and the group shows its **Total TLU**. Set your own factor where a local survey gives a better one; species without a listed factor count 0 until you do.
- **Group lot.** The **Group Lot** (the group's name unless you set one) is unique across groups and seasons. Send weights, milk yields and body condition scores as measurements with the group lot as their `unit_id`, or with an animal's tag as a `Serial` unit, and chart them with [SPC](spc.md).
- **Placements.** Each row places the group on a zone from a date, with an optional end date and head count: **Grazing** on a pasture or between the rows of a plot, **Housing** in its shed. A group holds one grazing and one housing placement at a time, so a herd can graze a plot by day and sleep in its shed at night. Each placement shows its area and its stocking rate in TLU per hectare, and the group shows today's zone and stocking rate.
- **Care tasks.** Vaccination, deworming, hoof care and weighing are dated tasks in the same table Crop Seasons use. `foames.foames_agriculture.herds.start_care_task` starts the Released revision of a task's work instruction as a Work Instruction Run, with the same permissions and restart rules as a season task, and the task's status follows its run.
- **Daily check.** `foames.foames_agriculture.tasks.check_livestock` raises Agent Suggestions for a care task still open past its planned end and for a group whose last placement has ended with no new one recorded.

## Feed and manure: the farm cycle

A **Farm Transfer** records one movement between plots and livestock:

- **Feed** goes to a Livestock Group from a Crop Season (cut-and-carry forage, crop residues), a plot or pasture, or a bought feed **Item**.
- **Manure** goes from a Livestock Group onto a Crop Season or plot, marked **Composted** or raw, with its nitrogen, phosphorus and potassium in kilograms when a lab result or a reference table gives them.

A transfer to a season with one plot takes that plot; a plot named with a season must be one of the season's plots. FoaMES converts kg, g, t and lb to **Quantity (kg)**; other units keep their quantity and stay out of the kilogram totals. Each transfer sets its **Source Lot** and **Destination Lot** (feed runs from the season lot, or the plot, or the item, to the group lot; manure runs from the group lot to the season lot or plot), so genealogy follows forage into the herd and manure back into the coffee. **Work Instruction Run** links the run that cut, carried or spread it. Operators create transfers, the same way they record floor work.

`foames.foames_agriculture.herds.farm_cycle` totals the transfers the user can read, optionally between two dates and for one group or season:

- per livestock group, the feed from the farm's own seasons and plots, the feed bought in, the share grown on the farm and the manure returned;
- per crop season or plot, the manure and nutrients applied, in kilograms and per hectare where the area is known, and the feed taken off it.

## USDA organic records (7 CFR Part 205)

An organic farm shows its certifying agent an organic system plan and the records behind it. FoaMES keeps those records in the same DocTypes the farm uses day to day:

| 7 CFR 205 | What the rule asks for | Where FoaMES keeps it |
| --- | --- | --- |
| 205.103 | Records of production and handling, kept at least 5 years | Crop Seasons, Livestock Groups, Farm Transfers, Work Instruction Runs, signed writes and the audit log |
| 205.201 | Organic system plan: practices and their frequency, inputs, monitoring, recordkeeping, commingling barriers | Crop Plan tasks and timing, [SOP](wiki/How-to-Control-SOPs.md) revisions, Farm Transfer inputs, care tasks |
| 205.203(c)(1) | Raw manure 120 days before harvest of crops whose edible part touches the soil, 90 days otherwise, unless composted | Crop Plan **Raw Manure Interval**, Farm Transfer **Composted** and the raw manure warning |
| 205.236 | Origin of livestock, with records that keep each animal's identity | Livestock Animal tag, birth date, dam and sire tags and status |
| 205.237 | Organic feed; ruminants graze at least 120 days a year | Feed transfers from the farm's own seasons and plots and bought feed; Grazing placements |
| 205.206 | Pest, weed and disease management, with National List substances only where other practices fall short | Crop Input Applications and their **National List Status** |
| 205.238 | Preventive health care; treated animals recorded and kept out of organic sale | Care tasks and their runs; Livestock Treatments and **Withdrawal Until** on the animal |
| 205.239, 205.240 | Outdoor access, pasture and the grazing season | Livestock Placements and their stocking rate |
| 205.272 | No commingling and no contact with prohibited substances | Unique season and group lots, with source and destination lots on every transfer |

Certification comes from a USDA-accredited certifying agent; FoaMES holds the plan, records and audit trail the agent inspects. Organic status on plots and lots, National List input checks, an organic system plan export, mass balance by lot, supplier and import certificates and grazing dry matter intake are tracked in [issue #256](https://github.com/CLR-Technologies-Inc/foames/issues/256).

## Crop protection and fertilizer applications

A **Crop Input Application** records one product applied to a Crop Season's plot: the date and time, **Input Type** (insecticide, fungicide, herbicide, nematicide, rodenticide, growth regulator, fertilizer, soil amendment or other), the product, its **Registration Number** with the national regulator, active ingredient, target, rate, area treated and quantity used, the applicator and their licence, the weather, and the Work Instruction Run that carried it out. A one-plot season fills in its plot, and a plot named on the application must be one of the season's plots.

The label's **Restricted-entry Interval (hours)** gives **Re-entry From**, the time workers may enter the plot again without protective equipment, as worker protection rules such as the EPA Worker Protection Standard (40 CFR Part 170) require. The label's **Pre-harvest Interval (days)** gives **Harvest From**, and the season shows **Harvest Hold Until**, the latest Harvest From date of its applications, so harvest planning reads one date. Organic seasons record each input's **National List Status** (Not Checked, Allowed, Restricted or Prohibited) for the certifying agent.

## Animal treatments and national ID

A **Livestock Treatment** records one veterinary treatment of a tagged animal, or of the whole group when the tag is blank: the date, product, active ingredient, registration number, dose, route, reason, who prescribed it and the prescription or Veterinary Feed Directive number. **Milk Withdrawal (days)** and **Meat Withdrawal (days)** give the dates milk and meat may enter the food chain again. Each treated animal's **Withdrawal Until** follows the latest of its treatments, and the group shows its **Milk Withdrawal Until** and **Meat Withdrawal Until** so the milking and sales plan reads one date per group. Under 7 CFR 205.238 a treated animal leaves the organic herd, and the treatment record is the evidence.

Each Livestock Animal also carries its **National ID** and the **ID Scheme** that issued it, so tags on the farm match the national identification and traceability register. A national ID appears once per scheme among a group's active animals.

## Water and produce safety

Vegetables, herbs and fruit grown beside coffee can fall under the FDA Produce Safety Rule (21 CFR Part 112). Coffee beans are on its list of produce rarely consumed raw (21 CFR 112.2(a)(1)), and a Crop Plan marks such crops with **Rarely Consumed Raw**. An **Agricultural Water Test** records a sample from a Water Source zone: its use (Growing, or Harvest and Post-harvest), the sampling date, the result date, generic E. coli per 100 mL, the method and the laboratory. A test shows Awaiting Result until its result date is in. Water for harvest and post-harvest use with detectable generic E. coli shows **Do Not Use**, after 21 CFR 112.44(a); the annual assessment of growing water under 21 CFR 112.43 draws on the same tests.

A Crop Plan marks foods on FDA's Food Traceability List (21 CFR Part 1, Subpart S) with **On the Food Traceability List**. For those crops the season lot is the traceability lot code, and the key data elements of the first tracking events come from records FoaMES already keeps:

| Tracking event | Key data elements | Where FoaMES keeps them |
| --- | --- | --- |
| Harvesting | Farm and field, commodity and variety, quantity and unit, harvest date | Crop Season plots, Crop Plan crop and variety, harvest measurements against the season lot, the harvest task's run |
| Cooling, initial packing | Traceability lot code, location, quantity, date | Season lot and the harvest lots under it, Work Instruction Runs at the packhouse zone |
| Shipping, receiving | Lot, quantity, source and destination | Farm Transfers and the ERP receipts named by External Reference |

FDA enforces the Food Traceability Rule from 20 July 2028.

## Deforestation-free lots (EUDR)

The EU Deforestation Regulation (Regulation (EU) 2023/1115, amended by Regulation (EU) 2025/2650) covers coffee, cocoa, oil palm, rubber, soya, wood and cattle placed on the EU market or exported from it. It applies from 30 December 2026 to large and medium operators and from 30 June 2027 to micro and small operators. Each lot needs the geolocation of the plots it came from, a check that the land was not deforested after 31 December 2020, a check that it was produced under the laws of the country of production, and the reference of its due diligence statement.

A Crop Plan names its **EUDR Commodity**, and its seasons show a **Deforestation-free (EUDR)** section; a Livestock Group of cattle shows the same section. The section records the **Country of Production**, the **Producer**, the **Land Check**, the **Legality Check**, the **Statement Reference** (the due diligence statement reference number, or the identifier of a micro or small primary operator's simplified declaration), the **Verification Number** and the **Evidence**.

`foames.foames_agriculture.deforestation.lot_geolocation` returns the lot's plots as the GeoJSON the EU information system imports: a FeatureCollection in WGS 84, longitude then latitude, six decimals, with **ProductionPlace**, **ProducerName**, **ProducerCountry** and, for points, **Area** in hectares. A season exports its plots and a cattle group exports every zone it was placed in. Polygons export as Polygon or MultiPolygon and a plot marked by a point or circle exports as a Point with its area. A plot over 4 ha needs a polygon, except for cattle, and the information system refuses polygons with holes, so the answer lists those plots with what each one needs. It also lists what the lot still needs before its statement.

## Buyer and regional schemes

Coffee, produce and livestock buyers audit farms against their own schemes. Each one reads the farm and plot register, the input and treatment records, the lots and their transfers, and the water and worker records listed above:

| Scheme | Where it applies | Records it reads | Where FoaMES keeps them |
| --- | --- | --- | --- |
| Rainforest Alliance Sustainable Agriculture Standard | Coffee, cocoa, tea and other crops sold under the seal | Farm and plot register with geodata, risk assessment, integrated pest management and agrochemical use, traceability of certified volumes | Facility Zone boundaries, Crop Seasons, Crop Input Applications, Farm Transfers and lots |
| 4C Code of Conduct | Green coffee | Farm register, good agricultural practices, agrochemical use, traceability of 4C volumes | Facility Zones, Crop Plan tasks and their runs, Crop Input Applications, season lots |
| Fairtrade Standard for Small-scale Producer Organizations | Cooperatives of smallholders | Member register, environmental practice and hazardous materials, traceability of Fairtrade volumes | Facility Zone tree per member farm, Crop Input Applications, season lots and Farm Transfers |
| GLOBALG.A.P. Integrated Farm Assurance | Fresh produce, flowers, other crops and livestock for retail | Site and plot register, plant protection and fertilizer records, water and hygiene, animal health and treatments, traceability and mass balance | Facility Zones, Crop Input Applications, Agricultural Water Tests, Livestock Treatments, lots and transfers |
| EU organic production, Regulation (EU) 2018/848 | Organic products sold in the EU | Conversion periods, inputs allowed by the regulation, animal treatments, separation of organic and non-organic lots | Crop Seasons and their inputs, Livestock Treatments, unique lots with source and destination on every transfer |
| East African Organic Products Standard (EAS 456) | Organic products in the East African Community, including participatory guarantee systems | Organic management of land and animals, inputs, records of production and sales | The same records as the 7 CFR 205 table above |

Certification comes from each scheme's approved certification bodies; FoaMES holds the records and audit trail they inspect.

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
