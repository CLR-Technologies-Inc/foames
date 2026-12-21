Where each ISA-95 Part 2 object lives in FoaMES, and what the B2MML connector does with it. Clause numbers are those of ANSI/ISA-95.00.02-2018, which IEC 62264-2 Ed. 3 (2026) shares; the standard's text is not reproduced. Field-by-field detail and examples: [docs/isa-95.md](https://github.com/CLR-Technologies-Inc/foames/blob/main/docs/isa-95.md).

| ISA-95 model (clause) | ISA-95 object | FoaMES | Connector |
| --- | --- | --- | --- |
| Personnel (5.4) | Personnel class | Role: the FoaMES roles | export |
| Personnel (5.4) | Person | User holding a FoaMES role | export (System Manager) |
| Role-based equipment (5.5) | Equipment at work center level | `Machine.line` | export, import |
| Role-based equipment (5.5) | Equipment at work unit level | Machine | export, import |
| Role-based equipment (5.5) | Equipment class | `Machine.machine_type` | export, import |
| Physical asset (5.6) | Physical asset | `Machine.asset_reference` (as the machine's `PhysicalAssetID`) | export |
| Material (5.7) | Material class | Material Handling Profile | export |
| Material (5.7) | Material definition | External Reference of type Item | export; import to the `foames_b2mml_import` hook |
| Material (5.7) | Material lot | Open Material Queue Entries with a batch | export; import to the hook |
| Process segment (5.8) | Process segment | Cycle Time Standard | export; import to the hook |
| Operations schedule (6.2) | Operations schedule | Production Schedule | export, import (as Draft) |
| Operations schedule (6.2.3) | Operations request | One job (an ERP work order) | export, import |
| Operations schedule (6.2.4) | Segment requirement | Production Schedule Job row, with its Scheduled Operation | export, import |

## Methods

| Method | Verb | Needs |
| --- | --- | --- |
| `foames.foames_adapters.b2mml.api.export_b2mml(information, verb, schedule, line)` | GET | read on the records exported; System Manager for `personnel` |
| `foames.foames_adapters.b2mml.api.import_b2mml(content, apply, line)` | POST | FoaMES Engineer or System Manager, plus read on Machine; with `apply=1`, create or write on Machine and create on Production Schedule |

`information` is one of `equipment`, `material`, `personnel`, `process_segment`, `operations_schedule`. `verb` is `Sync` by default, or `Process`, `Show`, `Change`, `Acknowledge`, `Respond`, `Get`, `Cancel`, or empty for the bare data element.

## B2MML releases

| Release | Namespace | Read | Written |
| --- | --- | --- | --- |
| V0401 | `http://www.wbf.org/xml/B2MML-V0401` | yes | no |
| V0600 | `http://www.mesa.org/xml/B2MML-V0600` | yes | no |
| V07xx | `http://www.mesa.org/xml/B2MML` | yes | yes, `releaseID="7.01"` |

The Business To Manufacturing Markup Language (B2MML) is used courtesy of MESA International.
