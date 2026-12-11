# The Floor View, downtime and suggestions

The Floor View is the page operators and supervisors keep open. It shows every enabled machine as a tile, with its state, its counts for the last day and its latest OEE, followed by the open suggestions that need a person's decision. This page covers using it, the downtime workflow around it, and the Agent Suggestion records it lists.

## Opening it

The page is at `/app/floor-view`, and in the desk search as **Floor View**. Any user with read access to Machine can open it: FoaMES Engineer, FoaMES Operator, FoaMES Quality or System Manager. It refreshes itself every 30 seconds and has a **Refresh** button for right now.

## Tiles

One tile per enabled Machine, in code order. The colour is the machine's current state:

| Colour | State | How a machine gets there |
| --- | --- | --- |
| Green | Running | A State event of Running (or an alias such as `run`, `auto`, `producing`) |
| Yellow | Idle | A State event of Idle (`ready`, `waiting`, `starved`, `blocked`) |
| Red | Down | A State event of Down (`fault`, `stopped`), or any Alarm event |
| Blue | Setup | A State event of Setup (`changeover`) |
| Grey | Unknown | No event yet, a State event of Unknown (the Sparkplug gateway sends one when a node or device dies), or no event for longer than **Mark Machine Unknown After** in Machine Data Settings, in which case the scheduler writes the Unknown state event itself with source System |

Each tile also shows when the machine was last seen, how many minutes since its last count ("No counts today" when there is none in the window), the good and scrap counts over the last day, and "OEE n %" from the machine's most recent OEE Period when one exists. Clicking a tile opens the Machine record.

A tile also shows the machine's open andon calls (see [andon.md](andon.md)) and its active work instruction runs, with the step each one is on. Clicking a run's badge opens it in the runner; **Work Instructions** at the top starts a new one (see [work-instructions.md](work-instructions.md)).

A grey tile is the one to look at first. Unknown time is loss in OEE, and a machine that was counting and then went quiet usually means a gateway, network or PLC problem rather than a stopped machine.

## Downtime

Downtime is opened and closed automatically from machine state. When a machine goes Down (by State event or Alarm), a **Downtime Record** with source Automatic opens at that timestamp; when the machine reaches any other state, the open record closes and its duration is computed. There is never more than one open record per machine.

What an operator adds is the **Reason**. Open the record (from the Downtime Record list, filtered on status Open, or from the Machine's connections) and pick a Downtime Reason. Until a reason is assigned the downtime counts as unplanned loss in OEE; once a reason flagged **Counts As Planned Downtime** is assigned, that time is excluded from the availability base instead. Notes are free text.

A Downtime Record can also be created by hand with source Manual, for a stoppage the machine did not report. Give it a start, an end and a reason. An end before the start is refused. A manual record counts in the downtime-by-reason figures and in OEE alike: the minutes it covers are downtime in the time ledger even if the machine kept reporting Running, and planned downtime if its reason counts as planned. It does not change the machine's current state on the Floor View.

The Floor View does not list downtime itself. The floor snapshot carries downtime per machine with the top reason over the window, and the suggestion rule below turns a dominant reason into a suggestion. For the full picture use the Downtime Record list with the standard filters and group-by.

## Suggestions

Below the tiles, the page lists every **Agent Suggestion** with status Open, each with a coloured border for its severity (red Critical, yellow Warning, grey Info), its category and who raised it. Clicking one opens the record.

A suggestion is a finding with evidence, for a person to act on. FoaMES never acts on a suggestion itself: it does not change machine states, close downtime, post to an ERP or touch anything in SCADA. The record has:

| Field | Meaning |
| --- | --- |
| Title, Suggestion | What was found and what to do about it |
| Category | Yield, Downtime, Quality, Release, Machine Data, ERP or Other |
| Severity | Info, Warning or Critical |
| Agent | `foames-rules` for the built-in rules, otherwise the name of the external agent that posted it |
| Reference | The record it is about, usually a Machine |
| Evidence | The numbers the suggestion rests on, as JSON, so the reader can check them |
| Rule Key | Identifies the finding. While a suggestion with this key is Open, the same finding is not raised again; if it was resolved and the finding recurs, the old record is reopened with the new evidence rather than duplicated |

### Working a suggestion

Set the **Status**:

- **Accepted**: someone will act on it. Write what will be done in **Resolution**.
- **Done**: the action is complete.
- **Dismissed**: not a real problem, or not worth acting on. Say why in Resolution so the next person does not reopen the question.

Moving a suggestion out of Open stamps **Resolved By** and **Resolved On**. Setting it back to Open clears them. FoaMES Engineer and FoaMES Operator can create and edit suggestions; FoaMES Quality can edit them.

### The built-in rules

The scheduler runs the rules every hour over the last day. The **Run suggestion rules** button on the Floor View runs them now and reports how many new suggestions were created; it is shown to users who may create Agent Suggestions (FoaMES Engineer, FoaMES Operator, System Manager). The rules are in `foames/foames_mes/suggestions.py` and are plain functions over the floor snapshot:

| Rule | Fires when | Category, severity |
| --- | --- | --- |
| Silent after counting | A machine has counted before, has not counted for 30 minutes or more, and is now Unknown | Machine Data, Warning |
| Running without counting | A machine has counted before, reports Running, and has not counted for 30 minutes or more | Downtime, Warning |
| Dominant downtime reason | One reason is half or more of a machine's downtime over the window, counting downtime that has no reason yet in the total | Downtime, Info |
| Missing ERP references | Any External Reference has resolved as Missing | ERP, Warning (one suggestion listing them) |
| Consumption with no output | A metered input counter (energy, water, gas, feed, steam, air, fuel, or one of these with a unit suffix such as `energy_kwh`) advanced over the window and the machine counted no good or scrap production | Yield, Warning (one per machine, resource and day) |

The consumption rule is for electrified and continuous units, whose cost is what they consume per unit made: a reactor held at power through a feed stop, a furnace kept hot with no orders. The time is usually booked as Idle already; the suggestion puts the consumption number on it so someone can decide whether the unit should be powered down or put in standby. If the unit was in fact producing, the finding means the production counter is not reaching FoaMES.

Andon calls that miss their targets are escalated by their own five-minute task rather than by the hourly rules, and once per call and target; see [andon.md](andon.md#escalation). The **Call for Help** button on the Floor View raises an andon call, and open calls show on their machine's tile.

The count-based rules measure from the machine's last count ever, so a machine that counted yesterday and runs without counting today is caught; a machine that has never counted at all, for example a new machine whose counter signal was never wired, shows on the Floor View as "No counts today" instead. They use the machine's last-seen time in their rule key, so a machine that goes quiet again after a fix raises a fresh suggestion. The downtime rule keys on machine, reason and the dated window, so it raises at most once per day per reason; a suggestion that was accepted, dismissed or done is reopened only when the finding recurs under the same key.

P&ID instruments linked to a machine add their own rule, for signals that went silent or read at a range limit; see [pid.md](pid.md#the-suggestion-rule).

Other apps register further rules through the `foames_suggestion_rules` hook, and external agents post their own suggestions through the API. Both are described in [agents/floor-agent.md](agents/floor-agent.md).

## The floor snapshot

Everything the page shows comes from one call, `foames.foames_mes.api.get_floor_snapshot(days=1)`, which returns a single JSON document:

```json
{
  "as_of": "2026-10-30 14:02:11",
  "machines": [
    {"name": "press-1", "title": "Press 1", "status": "Running", "last_seen": "2026-10-30 14:01:58",
     "machine_type": "Press", "ideal_cycle_seconds": 2.0, "minutes_since_count": 0.4,
     "counts": {"good": 9000, "scrap": 300},
     "shift": {"name": "Early", "start": "2026-10-30 06:00:00", "end": "2026-10-30 14:00:00"},
     "andon": [{"name": "ANDON-2026-00012", "call_type": "Material", "status": "Open", "minutes_open": 3.5}],
     "oee_today": {"oee": 69.0, "availability": 79.3, "performance": 89.9, "quality": 96.8}}
  ],
  "downtime_by_machine": [
    {"machine": "press-1", "period": "2026-10-29 to 2026-10-30", "total_minutes": 65, "unclassified_minutes": 0,
     "top_reason": "Planned maintenance", "top_minutes": 45}
  ],
  "external_references": [],
  "recognitions": [
    {"name": "REC-2026-00031", "kind": "Helping Hand", "recipient": "Ana Ruiz", "team": "Line 1",
     "machine": "press-1", "message": "Swapped the die in record time", "from": "Bo Chen",
     "recognized_at": "2026-10-30 11:20:04"}
  ],
  "open_suggestions": [
    {"name": "SUG-2026-00007", "title": "Jam is 60% of downtime on press-2", "category": "Downtime",
     "severity": "Info", "agent": "foames-rules", "reference_doctype": "Machine", "reference_name": "press-2"}
  ]
}
```

`external_references` lists only references with status Missing, and only when the caller may read External Reference. `recognitions` holds the recent thanks shown on the page; private ones and people who opted out never appear in it (see [recognition.md](recognition.md)). Other apps add sections to the snapshot through the `foames_floor_snapshot_extensions` hook. The same call is what an external agent or a SCADA screen uses to read the floor, so the page and the agents always see the same numbers.

### Paging, freshness and cost

`get_floor_snapshot(days, offset, limit)` always returns one page of machines in name order: `offset` skips machines, `limit` sets the page size up to 1000, and 0 or no limit returns the default page of 200. `total_machines` always reports the whole in-scope floor, `next_offset` gives the offset of the next page (null after the last), and `scope.machines` still names every machine the reader may see, so an agent walks the floor page by page with a bounded response each time. The alert sections (`andon_calls`, `work_instruction_runs`, `recognitions`, `open_suggestions`, `external_references`) stay floor-wide on every page, and `downtime_by_machine` covers the page's machines. The Floor View page reads every page in turn and draws the whole floor once. The scheduler's suggestion rules call `floor_snapshot()` inside the server and still see the whole floor in one read.

`as_of` is the moment the snapshot was built; the document is assembled fresh on every call and is never cached, so one reader's permission scope cannot leak into another's. Treat `as_of` as the freshness stamp: a snapshot older than a few poll intervals is stale, and there is no server-side cache to invalidate — just call again.

The per-machine work is batched: counts, latest OEE and downtime each cost a fixed number of queries however many machines the floor has, so the query count does not grow with plant size. `Machine Event` (machine, event_type, timestamp), `Downtime Record` (machine, start_time), `OEE Period` (machine, from_time) and the status columns of `External Reference` and `Agent Suggestion` carry indexes for exactly these reads. The enforced budget is a query-count regression test (`foames/foames_mes/test_floor.py`, `TestFloorSnapshotQueryBudget` and `TestFloorSnapshotAtScale`); measured p50/p95 latency and query counts at 100 machines print as `FLOOR_SNAPSHOT_BENCHMARK` JSON in the test log. Run the module with `FOAMES_FLOOR_SCALE=500` or `1000` on a bench site for the larger baselines.

## Roles at a glance

| Task | Role |
| --- | --- |
| Watch the Floor View | FoaMES Operator, Engineer, Quality |
| Assign a downtime reason, add a manual Downtime Record | FoaMES Operator, Engineer, Quality |
| Create Downtime Reasons and Machines, change Machine Data Settings | FoaMES Engineer |
| Accept, dismiss or complete a suggestion | FoaMES Operator, Engineer, Quality |
| Post machine events by hand or from a test script | FoaMES Operator, Engineer |
| Create OEE Periods by hand | FoaMES Engineer |
