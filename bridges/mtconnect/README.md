# foames-mtconnect

Read-only bridge from an MTConnect agent to FoaMES machine events. Most CNC machine tools offer MTConnect, either built into the control or through the builder's agent or adapter option, so one bridge covers many lathes, mills and machining centres without a vendor SDK. Standard library only.

It reads the agent's `probe`, `current` and `sample` documents over HTTP GET, follows the agent's buffer by sequence number, and posts to the signed machine-event webhook:

| MTConnect data | FoaMES event |
| --- | --- |
| Availability, EmergencyStop, ControllerMode, Execution | **State**: Unknown when unavailable, Down on a triggered emergency stop, Running when execution is ACTIVE (on any path), Setup in a manual or edit mode, Idle for READY, WAIT, STOPPED, INTERRUPTED, FEED_HOLD and the program stops, Unknown for any other value (override per value with `execution_states`). Sent only on a change |
| PartCount (no subType or ALL, GOOD, BAD/FAILED) | **Count**: `good`, or `total` when the machine also reports GOOD; `scrap` for BAD. Counters of one kind on several paths are added together. The bridge sends a running total that grows only by each path's own increase, so a path that first reports after the bridge starts, or a counter reset, adds no production; the totals and per-path values are kept in the checkpoint, so a restart or a fresh start after a buffer gap carries them on. TARGET and REMAINING are left out |
| Condition at Fault | **Alarm**, once per data item and native code until it returns to Normal; the state is sent again when the last fault clears |
| Condition at Warning, MESSAGE events | **Message** (`"warnings": "ignore"` turns the warnings off) |
| Any sample or event listed under `items` | **Measurement** or **Count**, scaled |

```bash
pip install .
export FOAMES_WEBHOOK_SECRET=...
python -m foames_mtconnect probe   --config examples/mtconnect.json
python -m foames_mtconnect current --config examples/mtconnect.json
python -m foames_mtconnect run     --config examples/mtconnect.json --dry-run --once
python -m foames_mtconnect run     --config examples/mtconnect.json --checkpoint state.json --site https://foames.example.com
python -m unittest discover -s tests -v
```

Event ids come from the agent's instance id, the device and the sequence number, so a restart, a replay or a retry is rejected by FoaMES as a duplicate rather than stored twice. `run` needs `--checkpoint` unless `--dry-run` is given. The checkpoint file holds the agent instance, the next sequence, the part-count totals and an outbox with the batch being posted; after a restart the bridge first posts any batch FoaMES never confirmed, then catches up on the agent's buffer, and if the buffer has moved on (or the agent restarted) it logs the gap and starts from the current values.

The bridge sends only GET requests to the agent, follows no redirects, refuses XML with a DOCTYPE or entity declaration, and posts to FoaMES only over https (http only to this computer). MTConnect itself is read-only: an agent has no request that writes to a machine.

The guide, with setup per machine and the configuration reference, is [docs/vendors/mtconnect/](../../docs/vendors/mtconnect/README.md).

Licensed under the Apache License, Version 2.0, like FoaMES. It was written from the public description of the MTConnect REST interface and document structure; it contains no MTConnect schema, example document, agent code or vendor SDK, and the test documents were written for these tests. MTConnect is a registered trademark of AMT (the Association for Manufacturing Technology); FoaMES is not certified by or affiliated with the MTConnect Institute.
