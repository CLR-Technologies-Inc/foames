# Offline machine-data fault replay

Use the replay track to check the arithmetic and message handling a FoaMES integration relies on before connecting a site. It runs synthetic event histories against FoaMES's real pure normalizer, HMAC verifier, counter arithmetic and OEE functions. It needs Python 3.10 or later, the repository checkout, and no Frappe installation, database, Docker daemon or network connection.

From `benchmarks/`:

```bash
python -m foames_bench replay list
python -m foames_bench replay verify --out runs/fault-replay
python -m foames_bench replay verify --scenarios counter-reset recovery-backfill
python -m unittest discover -s tests -p test_replay.py -v
```

The command returns **0** when every selected check passes, **1** when a check or component execution fails, and **2** for invalid scenarios, unknown scenario IDs or unreadable inputs/outputs. A failing check retains its expected and observed values in the report. An exception in one scenario is recorded as a failure and does not silently remove that scenario from the result.

`--out` writes `fault-replay.json` and `fault-replay.md`. The JSON includes each accepted/rejected arrival, counter delta, inferred watchdog event, time interval, measured ledger and OEE, plus every check. It records SHA-256 hashes of the scenarios, replay runner and four tested component files, and the source commit when Git is available. The file hashes identify the actual working-tree bytes even when that checkout has local edits. No cost, model ranking or agent benchmark score is assigned.

To test a different checkout, use `replay verify --repo /path/to/foames`. `$FOAMES_REPO` is also supported as for the other benchmark commands. A process that already imported FoaMES from a different checkout is refused; run a fresh Python process rather than accidentally testing cached modules from the wrong source.

## Built-in scenarios

All windows below have every minute planned. The fixture numbers were calculated separately from the FoaMES functions under test, with no reference to a model's benchmark submission.

| Scenario | Independent expected behavior |
| --- | --- |
| `outage-heartbeat-recovery` | Five-minute timeout; heartbeats/counts preserve Running through minute 13, a fresh state restores it at 20, and silence loses the final minute: 22 Running + 8 Unknown in 30 minutes; 12 good units. |
| `counter-reset` | 1000 → 1008 → 3 → 9 yields 8 + 0 + 6 = 14 good units, with 2 scrap. The first reading is a baseline. |
| `configured-rollover` | With modulus 100, 97 → 3 → 9 yields 6 + 6 = 12 good units; meter 98 → 4 → 8 yields 10 energy units, which do not enter production. |
| `late-duplicates` | After 120 at source minute 4, late 110 at minute 2 yields zero and cannot replace the baseline. A repeated ID is rejected; a new equal-value reading adds zero. Total production is 30. |
| `recovery-backfill` | The state is Unknown from 5 to 15. Recovery heartbeats and historical counts do not infer Running. Arrival-order deltas produce 22 good units; late backfill cannot double-count an interval. |
| `wire-validation` | Bad HMAC, expired request and unknown state are rejected. Only the valid baseline and later reading contribute, for 15 good units. |
| `unknown-until-state` | A counter at 12 and heartbeat at 14 establish liveness, not machine state. Only the new state at 18 ends Unknown: 7 Running + 13 Unknown in 20 minutes. |
| `empty-window` | Fifteen minutes with no events are fifteen Unknown minutes and zero production. |
| `clipped-window` | Window `[5,15)` carries the earlier state and partitions into 2 Running + 3 Idle + 2 Setup + 3 Down minutes. A reading exactly at 15 is excluded; output inside the window is 4. |
| `rejected-does-not-refresh` | Duplicate and invalid requests do not act as heartbeats. Unknown begins at minute 5 despite their later reception. |
| `alarm-stays-down` | An alarm at 2 is Down through the end of a 20-minute window. A known Down state is not changed to Unknown solely because the source stays silent. |

The self-tests plant regressions: counting a reset or first reading as production, ignoring known rollover, crediting Unknown as Running, suppressing the watchdog deadline, accepting invalid/expired signatures and accepting an unsupported state. Each causes the golden checks to fail. CLI tests execute the real command, check success/failure/invalid-input exit codes, verify generated reports, and run it with Frappe imports and socket construction blocked.

A decrease on a counter with a configured rollover is treated as a wrap by FoaMES. These readings alone cannot distinguish a controller reset from a wrap; the reset scenario deliberately has no rollover configured. A real integration needs appropriate gateway evidence or a separate counter epoch to resolve that ambiguity.

## Reuse with an integrator's synthetic history

Copy [the scenario file](../data/replay/scenarios.json), retain its schema version and replace or add a scenario:

```bash
python -m foames_bench replay list --scenario-file my-scenarios.json
python -m foames_bench replay verify --scenario-file my-scenarios.json --out runs/my-replay
```

The file is an object containing `schema_version: 1` and a nonempty `scenarios` array. Scenario IDs must be unique. Each scenario contains:

| Field | Meaning |
| --- | --- |
| `id`, `description` | Stable scenario name and the fault/acceptance criterion being checked. |
| `machine` | `source_id` and optional positive `counter_rollover`, using the machine's modulus rather than its maximum displayed value. Omit or set rollover to `null` for reset behavior. |
| `window` | Explicit `start` and `end` ISO 8601 timestamps. The window is half-open and must have positive duration. Naive timestamps mean UTC; offsets are converted to UTC. Every minute is planned. |
| `stale_after_minutes` | Positive watchdog threshold. |
| `ideal_cycle_seconds` | Optional positive ideal cycle time used by `compute_oee`. Omit or use `null` to exercise FoaMES's existing missing-cycle-time behavior. |
| `arrivals` | Array in reception order. Each has a nondecreasing `received_at` and an `event` in the [machine-data shape](../../docs/machine-data.md#event-shape). The event must name the scenario's machine and supply an explicit `id` and `timestamp`; source timestamps may arrive out of order. |
| `arrivals[].signature` | Optional `valid` (default), `invalid` or `expired`. The sender uses a fixed public test key and independent standard-library HMAC; the receiver is FoaMES's real verifier. This is never a site credential or a captured production request. |
| `expected` | Independently calculated `totals`, one `outcomes` and `deltas` item per arrival, all seven `ledger` fields, `watchdog_events`, and optional four OEE values. Use `null` deltas for non-count or rejected arrivals. See the complete examples in the fixture. |

Outcome values are `accepted`, `duplicate`, `signature-rejected` and `event-rejected`. Counter totals include a counter's zero-valued baseline if it is inside the window. All seven ledger fields are required: `planned_minutes`, `run_minutes`, `idle_minutes`, `setup_minutes`, `planned_downtime_minutes`, `unplanned_downtime_minutes` and `unknown_minutes`. There are no manual downtime records in this model, so planned downtime is zero. OEE fields are `availability`, `performance`, `quality` and `oee`.

Calculate golden values from the synthetic history and the acceptance requirement, not by copying the replay's observed output. The strict schema rejects missing and unknown fields and nonfinite numeric expectations, so a misspelled field or empty fixture cannot produce a vacuous pass. Numeric comparisons use `1e-9` relative and absolute tolerance; array order and counter-name sets must match. A scenario that describes an impossible golden result fails visibly instead of being silently adjusted.

## What the evidence establishes

The real FoaMES code exercised is:

- `gateway.mapping.normalise_event`, including state aliases and UTC conversion;
- `signing.verify` and its `sign` implementation, against independently generated sender HMACs;
- `counters.counter_delta` and `good_and_scrap`;
- `oee.ledger_from_states` and `compute_oee`.

The replay supplies an **in-memory projection** of arrival ordering, duplicate IDs and a watchdog. Before each arrival and at the end it checks whether the last accepted source timestamp is more than the threshold old. It stamps Unknown at that timestamp plus the threshold. Only State and Alarm events establish a state; other accepted events preserve liveness. Unknown and known Down do not repeatedly time out. Rejected arrivals do not refresh liveness. Historical backfill does not move last-seen backwards or replace a newer live state; its source timestamp can still contribute to the historical ledger. State changes are ordered by source timestamp, with creation order resolving ties.

This projection is an acceptance model, **not an execution of `Machine Event.process`, database uniqueness constraints or `mark_stale_machines_unknown`**. Those persistence and scheduling paths require the site's integration tests on Frappe v15 and v16. A difference between this model and site behavior is evidence to investigate, not proof the site passed. The report lists these limits beside every run.

The replay does not test signed HTTP transport, site authentication, database concurrency, downtime overlays, shift calendars, the write gate, ERP posting, physical equipment, or real production quantities. It has no endpoint or network option. Keep integration and commissioning evidence alongside the replay before deciding a plant connection is ready.
