# MTConnect machine tools

FoaMES reads CNC machine tools through an **MTConnect agent** with the read-only bridge in [`bridges/mtconnect`](../../../bridges/mtconnect/README.md). The bridge turns the machine's execution state, part counts and alarms into FoaMES machine events, so OEE, downtime, the Floor View and SPC work for a machine tool without a vendor SDK or a PLC gateway.

MTConnect is an open, read-only standard for machine tools. Many controls offer it, built in or as an option, and the builders' own agents or adapters, or the open-source reference agent, serve it. FoaMES does not certify or test any particular machine; check with the builder that the agent is enabled and which data items it reports.

## How it fits

```text
machine control --(builder's adapter or built-in agent)--> MTConnect agent :5000
        foames-mtconnect --GET probe / current / sample--> agent
        foames-mtconnect --signed POST--> FoaMES ingest_machine_events
```

The bridge runs outside the Frappe app, on any computer that can reach both the agent and the FoaMES site: the FoaMES server, a plant-floor PC or a small Linux edge box such as a Raspberry Pi. It needs Python 3.10 or later and nothing else.

## Setup

1. **Find the agent.** Ask the machine builder or your controls team for the agent's address, usually `http://<agent host>:5000`. Opening `http://<agent host>:5000/probe` in a browser shows its devices.
2. **Create the Machines in FoaMES** and give each a **Source ID** (for example `mill-1`). Set **Counter Rollover** if the control's part counter wraps.
3. **Copy the webhook secret** from Machine Data Settings into the environment that will run the bridge as `FOAMES_WEBHOOK_SECRET`.
4. **Write the configuration** (below) and check it without posting:

   ```bash
   cd bridges/mtconnect && pip install .
   python -m foames_mtconnect probe   --config mtconnect.json
   python -m foames_mtconnect current --config mtconnect.json
   ```

   `probe` lists each device, the FoaMES machine it maps to, and what is done with each data item (`state`, `count`, `alarm / message`, a configured item, or `-` for nothing). `current` prints the events the machine's current values would make.
5. **Run it** under a supervisor (systemd, Supervisor, a Windows service wrapper) so it restarts. The checkpoint file's folder must be writable by the service user; the bridge creates the folder when it can, but under `/var/lib` that needs root, so create it first (for example `sudo install -d -o foames -g foames /var/lib/foames`) or point `--checkpoint` at a folder the service user already owns:

   ```bash
   python -m foames_mtconnect run --config mtconnect.json --checkpoint /var/lib/foames/mtconnect-state.json \
     --site https://foames.example.com
   ```

The [discovery skill](../../agents/discovery/mtconnect/SKILL.md) walks an agent and an operator through settling these answers read-only before the configuration is written.

## Configuration

```json
{
  "agent": "http://10.0.7.20:5000",
  "machines": {"VMC-1": "mill-1", "Lathe-2": "lathe-2"},
  "execution_states": {"FEED_HOLD": "Idle"},
  "setup_modes": ["MANUAL", "MANUAL_DATA_INPUT", "EDIT"],
  "warnings": "message",
  "items": [{"match": "Sload", "as": "measurement", "name": "spindle_load"}],
  "count": 1000,
  "timeout": 10
}
```

| Key | Meaning |
| --- | --- |
| `agent` | The agent's base URL, `http://` or `https://`. Required |
| `device` | Optional: read only this device's path on the agent (`<agent>/<device>/current`) |
| `machines` | Agent device (by uuid or name) to FoaMES Source ID. Empty: every device, with its name as the Source ID. Given: devices not listed are skipped |
| `execution_states` | Override the FoaMES state for an Execution value, such as `{"FEED_HOLD": "Down"}` |
| `setup_modes` | ControllerMode values that mean Setup when the machine is not cutting |
| `warnings` | `message` (default) sends Condition warnings as Message events; `ignore` drops them |
| `items` | Extra data items to send. `match` is a data item id, name or type; `as` is `measurement` or `count`; `name` is the FoaMES measurement or counter name; `scale` multiplies the value |
| `count` | Most observations read per `sample` request (default 1000) |
| `timeout` | Seconds per request to the agent (default 10) |
| `ca_file` | For an agent behind https with a private CA: the CA certificate (PEM) to trust. Certificate and hostname checks cannot be turned off |

The file holds no secrets, and the bridge refuses one that looks like it does. An MTConnect agent normally needs no credentials.

## What is sent

| MTConnect | FoaMES |
| --- | --- |
| Availability UNAVAILABLE | State Unknown |
| EmergencyStop TRIGGERED | State Down |
| Execution ACTIVE | State Running |
| ControllerMode MANUAL, MANUAL_DATA_INPUT or EDIT while not ACTIVE | State Setup |
| Execution READY, WAIT, STOPPED, INTERRUPTED, FEED_HOLD, OPTIONAL_STOP, PROGRAM_STOPPED, PROGRAM_COMPLETED | State Idle |
| PartCount with no subType or ALL | Count `good`, or `total` when the machine also reports a GOOD count |
| PartCount GOOD / BAD or FAILED | Count `good` / `scrap` |
| Condition Fault | Alarm, with the native code and text; FoaMES marks the machine Down |
| Condition back to Normal | The current state again, which closes the downtime |
| Condition Warning, MESSAGE events | Message |
| Anything listed under `items` | Measurement or Count |

A State event goes only when the derived state changes. While a fault is active, state changes are held (FoaMES keeps the machine Down from the alarm) and the state is sent when the last fault clears. Part counts are the control's running totals: FoaMES stores the deltas, and a counter reset at a program or shift change counts zero rather than inventing production. A machine that reports only TARGET or REMAINING part counts gives no count; add its real counter under `items` with `as: count`.

## Restarts, gaps and duplicates

Every observation in an agent has a sequence number, and every event id the bridge sends is derived from the agent's instance id, the device and that number. Before each post the checkpoint file records, together, the agent instance, the next sequence after the batch and each machine's part-count totals and per-path values, so counts carry on across restarts and gaps without counting existing totals as new parts, and a restart never replays a batch onto totals that already hold it. If the bridge stops while a post is failing, that post is not sent again. Its part counts are usually not lost: the totals keep growing, so once FoaMES holds a reading for that counter it adds them to the next one it receives (a total of 100, then a failed post with 101 and 102, then 103 records 3 parts at 103). The exception is a counter FoaMES has never received: if the post that failed held its first reading, the next reading is the first one FoaMES sees and counts zero, so the parts in between are not recorded. The other events in that post, such as state changes and alarms, are lost. After a restart the bridge reads `current?at=` the checkpoint to know the state the machine was in, sends nothing for it, and reads the buffered `sample` documents from the checkpoint onwards. If the agent's buffer has already moved past the checkpoint, or the agent itself restarted (a new instance id), the bridge logs how much was lost and starts again from `current`. Events sent twice are rejected by FoaMES as duplicates.

When FoaMES cannot be reached, the running bridge keeps the events in memory and tries again with backoff, and reads nothing new until they are accepted. When the agent cannot be reached, it waits and reads again.

## Security

- Only GET requests to the agent; no redirects followed; answers over 32 MB or with a DOCTYPE or entity declaration are refused.
- Posts to FoaMES only over https (http only to the same computer), signed with the webhook secret from the environment.
- Keep the agent on the machine network. Agents usually serve plain http without authentication, so put the bridge next to the agent and let only the bridge's https post cross into the business network.

## Limits

- One agent per configuration file; run one bridge per agent.
- The XML interface only; the agent's JSON output and its `assets` request are not used.
- MTConnect 1.x and 2.x documents are read by element name, so namespaces do not matter. Data item types are taken from the agent's `probe`.
- Not yet run against a live agent: the tests use documents written for them.

## Terms

MTConnect is a royalty-free, open standard published by the MTConnect Institute (AMT). The bridge was written from the public description of the interface; it copies no specification text, schema, example document or agent code, which AMT owns. FoaMES does not claim MTConnect compliance or certification, and "MTConnect" is used here only to say what the bridge connects to. See the MTConnect row in [vendor-interoperability.md](../../vendor-interoperability.md).
