# Unit trace: AI calls and measurements per produced unit

The unit trace answers two questions about any unit FoaMES helps make: which AI model calls were
made about it, at what cost, and what its measurements say. A unit is a serial-numbered part, a
batch, a lot, a container or a work order. It is named by a type and an id, written as one key:
`serial:SN-0042`, `batch:B-17`, `work-order:WO-1001`. A unit's designation may change along the
process (a batch later split into serials); each designation is traced under its own key.

## Records

| DocType | What it holds |
| --- | --- |
| **Unit Visit** | A unit on a machine from `started_on` until `ended_on` (empty while it is still there), optionally under a work order or Job Card External Reference. A unit cannot have two open visits on one machine. |
| **AI Call Record** | One model call made through an AI gateway: model, provider, status, prompt, completion and total tokens, cost in USD as the gateway priced it, latency, trace id and link, session id, workflow run, gateway key and team, and the unit with how it was found. Created only by the intake. |
| **AI Session Link** | Ties a chat conversation or agent session id to a unit. Saving it also ties the calls that session already made. |
| **Unit Trace Settings** | Whether to keep prompt and response text (off), whether to resolve units by machine visit (on), the trace link template, and the control-limit baseline. |

Machine Event has optional **Unit Type**, **Unit ID** and **Unit Key** fields for a reading whose
sender knows the unit, for example an inline gauge that scans the part's code.

## Which unit a call concerns

1. **Explicit.** The request names the unit in its metadata (`foames_unit: "serial:SN-0042"`, or
   `foames_unit_type` and `foames_unit_id`) or carries the tag `foames-unit:serial:SN-0042`.
2. **Session.** The call's session id has an AI Session Link. Use this for chat: link the
   conversation to the unit once, and every call in it follows.
3. **Machine visit.** The request names a machine (`foames_machine`, its source id or code) and
   exactly one unit was on that machine when the call started.

When two units were on the machine (a batch oven holding two lots) the call is recorded as
**Ambiguous** with no unit, rather than guessed. A later session link can still assign it. A link
never overrides a unit the request named itself.

## Which readings belong to a unit

A Measurement event belongs to a unit when it names the unit, or when it was taken on a machine
while the unit was on it and names no other unit. Send the unit with the event when the gauge
knows it:

```json
{"machine": "CNC-01", "type": "Measurement", "name": "diameter", "value": 10.02, "unit": "mm",
 "foames_unit": "serial:SN-0042"}
```

A coordinate measuring machine or inspection system that writes QIF results can be imported directly: each measurement arrives with its part's serial number ([digital-twin.md](digital-twin.md#qif-measurement-results)).

A bare `unit` is the engineering unit, never the produced unit. A malformed `foames_unit` rejects
the event with the reason, so a sender's mistake is visible.

Each of the unit's machine measurements is judged against that machine's own control limits
(I-MR, from the readings in the baseline window before the unit's first reading, as in
[spc.md](spc.md)). A measurement with fewer baseline readings than the minimum shows **No limits**.
A reading on a limit is inside it.

## Gateway intake

`POST /api/method/foames.foames_unit_trace.api.ingest_ai_calls` with a JSON list of log entries,
or `{"calls": [...]}`, at most 500 at a time. Authenticate as a user with the **FoaMES Integration**
role using Frappe token authentication (`Authorization: token <api key>:<api secret>`). Each entry
follows LiteLLM's `StandardLoggingPayload`: `id`, `model`, `status`, `prompt_tokens`,
`completion_tokens`, `total_tokens`, `response_cost`, `startTime`, `endTime`, `trace_id`,
`session_id`, `request_tags` and `metadata` (with the caller's own keys under
`metadata.requester_metadata`). Entries from another gateway with the same keys work too.

The answer lists the accepted records, the call ids already recorded (a retried batch is safe) and
each rejected entry with its reason.

Prompt and response text is **not** stored unless **Store Prompt and Response Text** is on. The
trace store (for example Langfuse) keeps the text under its own access rules, and the AI Call
Record links to the trace through **Trace URL Template**
(`https://traces.example.com/project/<project id>/traces/{trace_id}`).

A gateway request that a unit trace can follow looks like this (OpenAI-compatible client through a
LiteLLM proxy):

```python
client.chat.completions.create(
    model="quality-assistant",
    messages=[...],
    extra_body={"metadata": {
        "foames_unit": "serial:SN-0042",
        "foames_machine": "CNC-01",
        "purpose": "first-article review",
        "session_id": "unit-serial-SN-0042",
    }},
)
```

LiteLLM's built-in HTTP logging callback (`generic_api`) needs an enterprise licence. A proxy on the
open-source licence can deliver the same entries with a small custom logger
(`litellm.integrations.custom_logger.CustomLogger`) whose `async_log_success_event` and
`async_log_failure_event` post `kwargs["standard_logging_object"]` to the intake.

## API

| Method | What it does |
| --- | --- |
| `foames.foames_unit_trace.api.start_unit_visit(unit_type, unit_id, machine, at, job_reference, note)` | A unit arrives at a machine |
| `foames.foames_unit_trace.api.end_unit_visit(unit_type, unit_id, machine, at)` | It leaves one machine, or every machine when none is given |
| `foames.foames_unit_trace.api.link_ai_session(session_id, unit_type, unit_id, note)` | Tie a conversation or agent session to a unit |
| `foames.foames_unit_trace.api.get_unit_trace(unit or unit_type + unit_id, limit)` | The unit's visits, AI calls, AI totals per model, and its measurements with control-limit and spec verdicts |

`get_unit_trace` returns only the records the user may read. The MCP server offers it as the
read-only tool `foames_get_unit_trace`.

## Report

**Unit Trace** (script report): one row per unit with AI calls or machine visits in the period,
with calls, failed calls, tokens, cost, models and machines. **Include Measurements** adds each
unit's readings and how many were out of control or out of spec, for the 200 units with the
highest AI cost. Calls and visits are counted within the selected period; readings cover each
unit's whole history. The **Measurements** column marks each unit's counts as Complete, Partial
(the unit has more readings than one trace returns) or Not looked up (beyond the first 200 units).

## Permissions

| Role | Unit Visit | AI Call Record | AI Session Link |
| --- | --- | --- | --- |
| FoaMES Operator, Engineer, Supervisor | create, write | read | create, write |
| FoaMES Quality | read | read | create, write |
| FoaMES Integration | create, write | create (the intake) | create, write |

## Code

| Module | Contents |
| --- | --- |
| `foames/foames_unit_trace/units.py` | Unit keys, unit resolution, gateway entry parsing, the unit ledger. No Frappe dependency. |
| `foames/foames_unit_trace/trace.py` | Recording calls, visits and session links; reading a unit's trace and its control limits. |
| `foames/foames_unit_trace/api.py` | The whitelisted methods and the MCP tool. |
| `foames/foames_unit_trace/report/unit_trace/` | The report. |
