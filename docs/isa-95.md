# ISA-95 alignment and the B2MML connector

FoaMES keeps the ISA-95 Part 2 resource and schedule objects in its own DocTypes and exchanges them as B2MML, the XML implementation of ISA-95. An ERP, a middleware layer or another MES sends a released work order or a plant hierarchy as B2MML, and FoaMES reads it. FoaMES sends its equipment, material, personnel, process segments and schedules back the same way. The connector lives in `foames/foames_adapters/b2mml`.

| Module | What it does |
| --- | --- |
| `isa95.py` | A neutral ISA-95 object model (dataclasses named after the standard's objects) and the mapping table below |
| `b2mml.py` | Reads B2MML into that model and writes it back; plain Python, `defusedxml` for parsing |
| `mapping.py` | Converts FoaMES records (as dicts) to ISA-95 objects and back; plain Python |
| `api.py` | Whitelisted `export_b2mml` and `import_b2mml`, applying the caller's permissions |

## The mapping

Clause numbers are those of ANSI/ISA-95.00.02-2018, which IEC 62264-2 Ed. 3 (2026) uses for the same models. The text of the standard is not reproduced; read it for the attribute definitions.

| ISA-95 model (clause) | ISA-95 object | FoaMES | Connector |
| --- | --- | --- | --- |
| Personnel (5.4) | Personnel class | Role: the FoaMES roles | export |
| Personnel (5.4) | Person | User holding a FoaMES role | export (System Manager) |
| Role-based equipment (5.5) | Equipment at work center level | `Machine.line` | export, import |
| Role-based equipment (5.5) | Equipment at work unit level | Machine | export, import |
| Role-based equipment (5.5) | Equipment class | `Machine.machine_type` | export, import |
| Physical asset (5.6) | Physical asset | `Machine.asset_reference` (the ERP asset) | export (as the machine's `PhysicalAssetID`) |
| Material (5.7) | Material class | Material Handling Profile | export |
| Material (5.7) | Material definition | External Reference of type Item | export; import goes to the hook |
| Material (5.7) | Material lot | Open Material Queue Entries with a batch, summed per batch | export; import goes to the hook |
| Process segment (5.8) | Process segment | Cycle Time Standard | export; import goes to the hook |
| Operations schedule (6.2) | Operations schedule | Production Schedule | export, import |
| Operations schedule (6.2.3) | Operations request | The rows of one job: an ERP work order | export, import |
| Operations schedule (6.2.4) | Segment requirement | One Production Schedule Job row, with its Scheduled Operation once built | export, import |

An ERP work order has no object of that name in Part 2. FoaMES exchanges it as an operations request whose operations are segment requirements, the pattern MES and ERP vendors use for B2MML schedules. IEC 62264-4 names the executable unit a job order; the same request carries it.

### Field by field

**Equipment.** Lines become `ProductionLine` equipment and machines `WorkCell` children. Machine fields travel as equipment properties: `Manufacturer`, `ModelNumber`, `SerialNumber`, `FirmwareVersion`, `SourceID`, `EquipmentComplexityLevel` and `IdealCycleTime` (seconds). On import, equipment at a work unit level (`WorkUnit`, `Unit`, `WorkCell`, `StorageUnit`), or leaf equipment with no level, becomes a Machine whose code is the equipment ID. Its nearest ancestor at a work center level gives the line, and its first equipment class gives the machine type. The same property IDs, or the Machine field names, fill the nameplate fields.

**Material.** Material Handling Profiles become material classes with their handling properties (material processing complexity, hazard, exposure band, moisture sensitivity, storage temperature, atmosphere, cleanliness, ESD, physical form, shortest time limit). Material definitions are the ERP items FoaMES knows. Lots carry status, quantity and unit, and a `StorageLocation` property naming the material queue. Quantities add up per unit: a lot queued as 1 kg and 500 g carries two `Quantity` elements. A line-scoped export carries only the classes and items that line's queues and bins use, including family profiles its queue entries name. Each export reads up to 10,000 records per record type and refuses a larger site with a message, so a document always goes out complete; export one line at a time there.

**Process segments.** A Cycle Time Standard becomes a process segment. Its machine becomes the equipment specification, an operator becomes a personnel specification when the cycle has manual time, and its item becomes the produced material. Cycle, setup, automatic and manual time, parts per cycle and allowance travel as parameters. Labour and machine rates stay on the site.

**Schedules.** Each job is an operations request, with its earliest release as the start, its latest due date as the end, and its priority. Each row is a segment requirement. Its operation is the process segment ID, and its setup plus run time is the duration. The quantity and setup group are parameters, and its machines or machine type are the equipment requirement. A row that has been scheduled carries its machine, its planned start and end, and its status.

## Exporting

```bash
curl -s -H "Authorization: token $KEY:$SECRET" \
  "$SITE/api/method/foames.foames_adapters.b2mml.api.export_b2mml?information=equipment"
```

| Argument | Values |
| --- | --- |
| `information` | `equipment`, `material`, `personnel`, `process_segment`, `operations_schedule` |
| `verb` | `Sync` (default), `Process`, `Show`, `Change`, `Acknowledge`, `Respond`, `Get`, `Cancel`, or empty for the bare data element |
| `schedule` | The Production Schedule for `operations_schedule`; the latest published one by default |
| `line` | Only this line's machines, the material in their queues and their cycle time standards |

The export writes B2MML V0700 elements in the order the schemas declare them, in the namespace `http://www.mesa.org/xml/B2MML`, with `releaseID="7.01"` on a transaction. A material lot's storage location travels as a lot property, because releases type `StorageLocation` differently. The MCP tool `foames_export_b2mml` returns the same text to an agent.

## Importing

`import_b2mml` is a POST method that takes the document as `content`:

1. Without `apply`, it parses the document and reports what it would do: counts per object, the machines it would create and update, the schedule rows, and warnings. Nothing is written.
2. With `apply=1`, it creates or updates Machines from work-unit equipment (needs create or write on Machine). It then creates a **Draft** Production Schedule from an operations schedule (needs create on Production Schedule), with the `EDD` rule. It starts at the earliest release (or now, once that release has passed) and its horizon covers the due dates up to 90 days; a warning names the date beyond which operations stay unscheduled. The Draft takes its title from the schedule, or from the request IDs when the document carries bare operations requests. A person reviews the rows, builds and publishes it as usual. Machines the site does not know are left out of a row with a warning, so import the equipment first. A segment whose named machines are all unknown is held back with a warning, so a requirement for specific equipment never widens to any machine. An equipment's line follows the hierarchy, so equipment moved to the top level leaves its line. A retried import finds the Draft with the same title and line and returns it with a warning, and **Get Operations** keeps imported rows when it refreshes the demand sources. Segment `SetupGroup` parameters come back as setup groups, so a schedule exported and imported again keeps its shared setups. Imported documents nest elements at most 64 levels deep.
3. Material definitions and lots, persons and process segments go to every function registered under the `foames_b2mml_import` hook, called with `(doc, apply)`. Personnel classes go there too. Items, batches and people live in the ERP and the user directory. An ERP adapter decides what to create there: it reads only when `apply` is false, and when `apply` is true it sends each write to another system through the write gate (a gated outbox or `request_write`), so read-only mode, sign-off and the write audit log cover it. Each hook runs in its own savepoint; a hook that raises has its writes undone and its error reported in `hooks`, and the other hooks still run.

The reader accepts any B2MML release by element name: V0401 (`http://www.wbf.org/xml/B2MML-V0401`), V0600 (`…/B2MML-V0600`) and V07xx (`http://www.mesa.org/xml/B2MML`). It reads a bare data element, an `…Information` element, or a transaction (`SyncEquipmentInformation`, `ProcessOperationsSchedule`, …) with a `DataArea`. Nested segment requirements are flattened in document order. Date-times with an offset are converted to the site's time zone. Durations use ISO 8601 and are refused when they use years or months, which have no fixed length. Documents over 16 MiB or 250,000 elements, DTDs and entities are refused.

## Credits and licences

- B2MML is published by MESA International (https://github.com/MESAInternational/B2MML-BatchML). The Business To Manufacturing Markup Language (B2MML) is used courtesy of MESA International. FoaMES contains none of its schema files; it reads and writes the element names they define.
- The alignment follows the approach of Chen Li, Soujanya Mantravadi and Charles Møller, "AAU Open Source MES Architecture for Smart Factories: Exploiting ISA 95", IEEE INDIN 2020, pp. 369–373, doi:10.1109/INDIN45582.2020.9442130. They identified MES functions and objects from ISA-95 and built the MES on open ERP modules. FoaMES does the same on Frappe, with the ERP kept behind adapters.
- ISA-95 (ANSI/ISA-95.00.02-2018) and IEC 62264-2 are copyrighted standards. This page names their clauses and objects and describes the FoaMES mapping in its own words.
