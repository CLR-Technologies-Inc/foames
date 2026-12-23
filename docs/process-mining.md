# Process mining in FoaMES

The FoaMES Process Mining module turns what the site records into event logs and runs the standard process-mining analyses over them. It answers the questions a Lean or Six Sigma engineer asks of real floor data: which paths do orders really take, how often, how long does each step take and wait, where does rework happen, and does the floor run the process the way it was defined.

Everything in the analysis core is plain Python with no Frappe dependency (`foames/foames_process_mining/eventlog.py`, `xes.py`, `ocel.py`, `discovery.py`, `conformance.py`), so it can be used in a notebook or another app. The DocTypes, extractors and API bind it to a site.

## The event log

| Term | Meaning in FoaMES |
| --- | --- |
| Case | The thing a trace follows: a work order, a lot, a machine-day, a downtime episode |
| Activity | What happened: an operation, a machine state, an inspection |
| Lifecycle | `start` or `complete` (the XES standard lifecycle), so an activity with a duration is two events |
| Resource | Who or what performed it: a machine, a workstation, an operator |
| Objects | Every entity the event touched, by type (`machine`, `lot`, `work_order`), for object-centric mining |

## Where events come from

| Source | How | Case |
| --- | --- | --- |
| Machine states (built in) | Every processed `State` and `Alarm` Machine Event | `<machine>:<date>` |
| Downtime (built in) | Every Downtime Record as a `Down` start/complete pair with its reason | the Downtime Record |
| Event Log Source | A field map over any DocType on the site: case, activity (or a fixed name), timestamp, optional end timestamp, resource, filters, attribute and object fields | the mapped field |
| Other apps | Dotted paths under the `foames_process_event_extractors` hook, called with `(since, until)` | whatever they return |

An Event Log Source names its DocType as text and resolves it at run time. This is how ERP records are mined without the core linking to them: when the DocType is not installed the source is skipped, so a site without that ERP still installs and runs. A mapping names the fields that become the case, the activity, the timestamps and the resource; the vendor guides under [vendors/](vendors/README.md) give typical mappings for their ERP's records. Use **Preview events** on the form to check a mapping before relying on it.

User-facing extraction applies the session user's Machine User Permissions. The built-in queries
read only those machines. Mapped sources and hook extractors keep their existing interfaces, but a
machine-scoped event must list every machine it concerns in `objects["machine"]`. When a user is
restricted to some machines, an extension event without that scope is omitted; events naming any
machine outside the allowed set are omitted for that reader. Event Log Source previews use the same
rule, and saved logs are narrowed before API or document analyses and exports. Internal callers of
`build_event_log` remain site-wide unless they pass `for_user=True`.

## Saved logs

A **Process Event Log** is an extraction you keep: a window, the sources to use, and the events as JSON on the record. **Extract** builds it; **Analyse > Discover** shows the directly-follows graph, variants and a Graphviz DOT rendering; **Analyse > Check against another log** replays it on the graph discovered from a reference log (for example a golden week); **Export** attaches the log as an XES or OCEL 2.0 file for ProM, PM4Py, Celonis, Disco or any other tool.

Every saved or on-the-fly extraction requires both ends of a window no longer than 31 days. One extraction may read at most 10,000 source rows and retain at most 10,000 events, 5,000 cases, 100,000 attributes and object references, 25 sources, and 8 MiB of event data; XES and OCEL output is limited to 32 MiB. The database queries receive the remaining row budget before execution, and any overflow rejects the extraction instead of returning a partial log. Hook extractors receive the same bounded window and their yielded events share the event, case, attribute and byte budgets.

## Analyses

| Analysis | Function | What it returns |
| --- | --- | --- |
| Discovery | `discovery.discover_dfg(log)` | Directly-follows graph with counts, start and end activities, and the time between each pair; `.filter(min_edge_count)` drops rare paths; `.to_dot()` draws it |
| Variants | `discovery.variant_table(log)` | Each distinct path with its share of cases and median duration |
| Performance | `discovery.throughput(log)`, `activity_durations(log)`, `bottlenecks(log)` | Case cycle time, service and waiting time per activity from start/complete pairs, the activities cases queue in front of |
| Rework | `discovery.rework(log)` | Activities repeated within a case |
| Conformance | `conformance.check_conformance(log, model)` | Per-trace replay with deviations classified as wrong start, unknown activity, disallowed transition or wrong end; fitness is the share of conforming moves |
| Footprints | `conformance.footprint(model)`, `compare_footprints(a, b)` | The Alpha relations (`->`, `<-`, `||`, `#`) and a cell-by-cell comparison of two models |
| Before/after performance | `comparison.compare_periods(baseline, after, ...)` | Explicit-window completion rates, observed cycle times, open-case coverage, rework, recorded waits and product-cohort comparisons; withholds changes when the cohorts cannot be compared |

A reference model is a directly-follows graph. Build one with `conformance.model_from_sequence([...])` for a strict sequence, `conformance.model_from_log(golden_log)` from known-good runs, or `DirectlyFollowsGraph.from_dict(...)` from JSON another system supplies.

## API

All methods are under `foames.foames_process_mining.api`. The existing single-log methods take either `event_log` (a saved Process Event Log name) or `since`, `until` and `sources` to build a log on the fly. They need read permission on Process Event Log. The comparison method uses two saved snapshots and checks read permission on both documents.

| Method | Purpose |
| --- | --- |
| `summary` | Counts and span of the log |
| `events` | The events as dicts |
| `discover` | DFG, variants, throughput, activity durations, bottlenecks and rework; `dot=1` adds the DOT text |
| `check_conformance` | `model` is a DFG dict, a JSON list of activities (strict sequence) or a saved log's name; returns the replay report and the footprint comparison |
| `export` | The log as XES XML or OCEL 2.0 JSON text (`fmt=xes` or `ocel`); `vocabulary=isa95` names event objects by ISA-95 object models |
| `compare_periods` | Read-only comparison of **two saved, extracted** logs; requires explicit observation windows and start/completion activities. Checks read permission on both documents before loading either event payload. See below. |

An agent working through MCP calls these the same way it calls the floor API, and posts what it finds as an Agent Suggestion; see [agents/floor-agent.md](agents/floor-agent.md).

## Comparing performance before and after a change

Use `compare_periods` to measure an observed change without treating a shorter, unfinished trace as a faster completed job. Choose two saved Process Event Logs, extract both, and name the process boundaries and observation windows. Each half-open `[since, until)` window must be inside its log's extraction window; the after window starts at or after the baseline window ends. Extract enough history before the observation window to preserve starts of work that finishes inside it.

The API arguments are `baseline_event_log`, `after_event_log`, `baseline_since`, `baseline_until`, `after_since`, `after_until`, `start_activity`, `completion_activity`, optional `start_lifecycle` (`start`, the default, or `complete` for milestone-only logs), and optional `cohort_attribute` such as `product`. The read-only MCP tool is `foames_mining_compare_periods`, with the same arguments. This method reads saved snapshots; it does not extract live records or create suggestions.

The result has `baseline`, `after`, `aggregate_changes` and `stratum_comparisons`. `cohort_mix_equal` is `null` when the product mix cannot be observed. Each period reports its explicit UTC window and:

- **Completion cohort and rate:** a case counts once at its first `complete` event for the declared completion activity inside the window. The denominator is the full supplied window in elapsed hours, including hours with no events. These are observed case completions, not good-unit production, scheduled capacity or OEE. Missing events can reduce the observed rate.
- **Observed cycle time:** a completed case contributes only when its declared start event is present and does not follow its completion. Mean, median, minimum and maximum are in seconds, with their case count. No start is inferred from the first unrelated event. A real, recorded start before the window is retained. Empty cycle cohorts return `null` statistics.
- **Coverage:** completed cases without starts, reversed boundaries, open cases with observed starts, and unclassified cases with neither a start nor a completion remain separate. The population includes completions inside the window and unfinished cases with either a window event or an observed earlier start. Earlier-completed cases are excluded; open work that carried into the period can have no events inside it. A completion at `until` belongs to the next period. A future completion present in an export cannot close a case before this cutoff.
- **Rework and waits:** repeated completed activities are counted per fully observed completed case. Rework rates use that same cohort as denominator. Waiting observations require an actual start after a preceding completion; a completion-only gap is not labelled waiting. The bottleneck rows include their observation counts. These are sequential trace observations, not proof that a particular resource caused a queue.
- **Cohort and variant mix:** variant sequences describe the fully observed cycle cohort. A string-valued event attribute identifies product cohorts; values must agree within a case up to its completion, or up to the cutoff for unfinished cases. Missing, invalid and conflicting values remain distinct unknown groups. No default product is invented.

`aggregate_changes` contains differences and relative changes only when known product cohorts have the same completed-case proportions in both periods. Without a declared attribute, with unknown products, changed proportions, duplicate or repeated terminal events, overlapping completed case IDs, or a missing completed cohort, the relevant changes are `null` with `withheld_reasons`. Known-product `stratum_comparisons` remain available when aggregate product mix changes. Within each scope, incomplete boundaries and unfinished cases also withhold the cycle-time change; completion rates can still be measured. A missing comparison denominator never becomes a percentage.

These gates prevent an aggregate mix shift or a censored job from receiving a numeric improvement claim. They do not control staffing, season, maintenance, feed quality or missing source events. `causal_effect` is always `null`; review the reported evidence and confounders before drawing conclusions. Events after a first completion and identical activity/timestamp rows are reported for inspection, and repeated terminal events never increase the completed case count.

This example runs without a site and shows why cycle time and completion rate must be assessed separately:

```python
from datetime import datetime, timedelta, timezone
from foames.foames_process_mining.comparison import compare_periods
from foames.foames_process_mining.eventlog import Event, EventLog

day = datetime(2026, 1, 1, tzinfo=timezone.utc)
next_day = day + timedelta(days=1)

def job(case, start, minutes):
    return [
        Event(case, "Cut", start, lifecycle="start", attributes={"product": "A"}),
        Event(case, "Pack", start + timedelta(minutes=minutes), attributes={"product": "A"}),
    ]

result = compare_periods(
    EventLog(job("B1", day, 10) + job("B2", day + timedelta(minutes=20), 20)),
    EventLog(job("A1", next_day, 6) + job("A2", next_day + timedelta(minutes=20), 8)),
    baseline_window=(day, day + timedelta(hours=1)),
    after_window=(next_day, next_day + timedelta(hours=2)),
    start_activity="Cut", completion_activity="Pack", cohort_attribute="product",
)
assert result["baseline"]["cycle_time_seconds"]["median"] == 900
assert result["after"]["cycle_time_seconds"]["median"] == 420
assert result["baseline"]["completed_cases_per_hour"] == 2
assert result["after"]["completed_cases_per_hour"] == 1
assert result["aggregate_changes"]["median_cycle_seconds"]["difference"] == -480
assert result["causal_effect"] is None
```

The observed completed jobs were faster after the change, while observed completions per hour fell. Neither observation establishes the intervention's effect. For site-side verification, run `bench --site <site> run-tests --app foames --module foames.foames_process_mining.doctype.process_event_log.test_process_comparison` on both supported Frappe versions. The pure arithmetic tests are in `foames.foames_process_mining.test_process_comparison_logic`; API orchestration tests in `foames.foames_process_mining.test_comparison_api_contract` can also run offline with the benchmark's Frappe import stub.

## ISA-95 object vocabulary

Extractors name the objects an event touches in FoaMES terms. `export(..., vocabulary="isa95")` renames those object types to the ISA-95 Part 2 (IEC 62264-2) object models before writing XES or OCEL, so an object-centric tool groups the same events by equipment, material lot or operations request. The pure rules are in `foames/foames_process_mining/isa95.py` (`to_isa95`, `isa95_object_type`, `object_model_table`).

| ISA-95 object model | Clause | FoaMES object types |
| --- | --- | --- |
| Person | 5.4 | person, personnel, operator, employee, user |
| Equipment | 5.5 | equipment, machine, workstation, work_center, work_unit, line, unit, cell |
| PhysicalAsset | 5.6 | physical_asset, asset, facility_asset |
| MaterialDefinition | 5.7 | material_definition, material, item, product |
| MaterialLot | 5.7 | material_lot, lot, batch, serial_no, serial |
| MaterialSubLot | 5.7 | material_sublot, sublot |
| ProcessSegment | 5.8 | process_segment, operation, routing_step |
| OperationsDefinition | 6.1 | operations_definition, recipe, routing, bom |
| OperationsSchedule | 6.2 | operations_schedule, production_schedule, schedule |
| OperationsRequest | 6.2.3 | operations_request, work_order, job_order, production_order |
| SegmentRequirement | 6.2.4 | segment_requirement, job_card |
| OperationsResponse | 6.3 | operations_response, production_report |

Names match case-insensitively, with spaces and hyphens read as underscores. Types outside the table, such as `downtime`, keep their FoaMES name. When two FoaMES types land on one model (a `machine` and a `unit`), their ids merge without duplicates. The XES export carries the log attribute `foames:object_vocabulary = isa95`; the OCEL export shows the vocabulary through its `objectTypes`, which list the ISA-95 model names. OCEL object ids are unique across types: when two objects share an id, the later one is qualified with its type and records the original id in the object attribute `foames:raw_id`, which the importer restores; every other id imports exactly as written. ISA-88 batch history from `foames.foames_mes.isa88.batch_events` ([isa-88-opcua.md](isa-88-opcua.md)) names its batch, unit and recipe objects, which read as MaterialLot, Equipment and OperationsDefinition. Clause numbers follow ISA-95.00.02-2018 and IEC 62264-2 Ed.3, which share their numbering; the table is our own summary of those object models.

## Standards and prior art

XES follows IEEE 1849-2016 with the concept, time, lifecycle and organizational extensions. OCEL follows the OCEL 2.0 JSON specification. The directly-follows graph, footprint matrix and replay fitness follow the textbook definitions in van der Aalst, *Process Mining: Data Science in Action* (2016). No third-party process-mining library is required; logs export to all of them.

Using MES event data as the shared source for process mining and a production digital twin follows Lanzini, Ferretti and Zanoni, "Towards the Implementation and Integration of a Digital Twin in a Discrete Manufacturing Context", *Processes* 12(11), 2384 (2024), [doi:10.3390/pr12112384](https://doi.org/10.3390/pr12112384) (CC BY 4.0). The ISA-95 object vocabulary keeps those logs aligned with the object models that MES-to-ERP exchanges already use.
