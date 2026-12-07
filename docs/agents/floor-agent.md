# Agent playbook: reading the floor and raising suggestions

FoaMES exposes the plant floor to agents as one snapshot and takes suggestions back as records people act on. An agent needs a user with the FoaMES Engineer or FoaMES Operator role.

| Method | Purpose |
| --- | --- |
| `foames.foames_mes.api.get_floor_snapshot(days=1, offset=0, limit=0)` | Machines (state, last seen, current job as `current_job` with its ERP id and label, counts of the last `days`, minutes since the last count, latest OEE, the running shift as `shift` when the machine has a Shift Pattern, open andon calls as `andon`, active work instruction runs as `work_instruction_runs`), downtime by machine with the top reason, ERP references that resolved as Missing, open suggestions, and any section another app adds through the `foames_floor_snapshot_extensions` hook. The snapshot is always paged: `offset`/`limit` choose the machines in name order (`limit` 0 returns the default page of 200; a positive `limit` returns a page of at most 1000); `total_machines` reports the whole in-scope floor, `next_offset` is the offset of the next page (null after the last) and `as_of` is the freshness stamp — the snapshot is rebuilt on every call and never cached. |
| `foames.foames_mes.api.post_suggestion(title, category, suggestion, agent, severity, reference_doctype, reference_name, evidence, rule_key)` | Creates an Agent Suggestion. Pass a stable `rule_key` for a finding so repeats are not raised again while it is open. `evidence` is the numbers the suggestion rests on. |
| `foames.foames_mes.api.run_suggestion_rules(days=1)` | Runs the built-in rules now (silent or stalled machines, dominant downtime reason, missing ERP references, control chart signals on Measurement events) and any rule registered through the `foames_suggestion_rules` hook. The scheduler runs them hourly. |
| `foames.foames_mes.spc_monitor.get_control_chart(machine, measurement, from_date, to_date, chart, subgroup_size, baseline_points, rules)` | An I-MR or X-bar R control chart of one machine measurement: points, centre line, limits and run-rule signals. See [../spc.md](../spc.md). |
| `foames.foames_mes.doctype.oee_period.oee_period.get_oee(machine, from_time, to_time, planned_minutes)` | OEE on demand with the time ledger and notes. |

| `foames.foames_mes.api.set_current_job(machine, reference, at=None)` | Tells FoaMES which job (an External Reference of type Job Card) a machine is working on, so its counts and run time roll up to that job; no reference ends the job. |

Over MCP these are the tools `foames_get_floor_snapshot`, `foames_post_suggestion`, `foames_run_suggestion_rules`, `foames_get_oee` and `foames_set_current_job`, next to `foames_list_machines`, `foames_get_machine`, `foames_list_downtime`, `foames_downtime_by_reason`, `foames_list_suggestions` and the `foames_mining_*` tools. Connecting a client and the full list are in [../mcp.md](../mcp.md).

Before advising on one machine, read its Equipment Complexity Level with `foames_get_equipment_profile(machine, tier)`. It says whether an agent of your model tier may advise on it, and who reviews: one expert at ECL 4, a team of experts at ECL 5. The [equipment agent](equipment-agent/SKILL.md) and [materials agent](materials-agent/SKILL.md) skills build on this playbook.

Rules for an agent:

- Suggest, never act. Releases, holds, dispositions and ERP postings are done by people through the DocTypes; an agent's output is an Agent Suggestion with evidence.
- Quote the numbers from the snapshot in `evidence` so a person can check them.
- Categories: Yield, Downtime, Quality, Release, Machine Data, ERP, Other. Severity: Info, Warning, Critical.
- Unknown time (no machine signal) is loss, not production. Do not infer output from silence.
