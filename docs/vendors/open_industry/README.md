# Open Industry Project simulator

The [Open Industry Project](https://github.com/Open-Industry-Project/Open-Industry-Project) is a free
warehouse and manufacturing simulator (TypeScript, three.js and Jolt physics; MIT License,
Copyright (c) 2024-present, Automation Standard LLC and Contributors). It has conveyors, sensors,
diverters, robots and AGVs, and a built-in PLC that runs IEC 61131-3 Structured Text and Ladder
Diagram. The program in its PLC panel is published by variable name on an **OPC UA server**
(desktop app) and through an **MQTT publisher** (desktop app or browser tab).

FoaMES uses it as a virtual plant: live machine data for demos, development and agent tests
without hardware. The bridge in [`bridges/open_industry`](../../../bridges/open_industry/README.md)
reads those variables and posts FoaMES machine events. FoaMES contains none of the simulator's
code and is not affiliated with it.

It is a discrete material-handling simulator. It does not model batch or continuous process
chemistry.

## How the simulator publishes a program

From the simulator's own guides, at commit `69f40e8` (the project has no releases yet):

| | OPC UA server | MQTT publisher |
| --- | --- | --- |
| Runs in | the desktop app (Windows, Linux) | the desktop app, or a browser tab through a broker's WebSocket listener |
| Address | `opc.tcp://127.0.0.1:4843` by default (not 4840); loopback unless *Reachable from the network* is ticked | `mqtt://127.0.0.1:1883` by default, under the topic prefix `oip` |
| A variable `Main.GoodOut` | node `ns=1;s=Main.GoodOut`, under Objects > PLC > Main | retained topic `oip/tags/Main/GoodOut`, the value as text |
| A function block member `Strokes.CV` | `ns=1;s=Main.Strokes.CV` | `oip/tags/Main/Strokes/CV` |
| While the simulation is stopped | every value reads BadOutOfService | `oip/status` reads `stopped` (and `offline` once the simulator is gone) |
| Types | BOOL Boolean, INT Int16, DINT Int32, REAL Float, LREAL Double, STRING String, TIME a Double of milliseconds | `true`/`false`, decimal numbers, text; TIME in milliseconds |
| Security | policy None, anonymous login only | whatever the broker requires |
| Writes | a client may write operator variables (a Start button, a setpoint) | a message on `oip/set/...` writes one |

## Read-only

The bridge never writes. The OPC UA source only reads values and never calls a write service. The
MQTT source subscribes only to `<prefix>/status` and `<prefix>/tags/#` and never publishes, so it
cannot reach `<prefix>/set/...`. A test checks the bridge's code for write calls. Starting,
stopping and resetting the line stay with the person at the simulator.

The simulator's OPC UA server is unsecured (policy None, anonymous, and writable operator
variables). Keep it on loopback, or on a closed test network, never on a plant network.

## The tag map

```json
{
  "source": {"name": "oip-sorting-1", "type": "opcua", "endpoint": "opc.tcp://127.0.0.1:4843"},
  "poll_seconds": 0.5,
  "on_stop": "Unknown",
  "tags": [
    {"tag": "Main.LineState", "machine": "oip-conveyor-1", "type": "State", "states": {"0": "Idle", "1": "Running", "2": "Down"}},
    {"tag": "Main.GoodOut", "machine": "oip-conveyor-1", "type": "Count", "counter": "good"},
    {"tag": "Main.RejectOut", "machine": "oip-conveyor-1", "type": "Count", "counter": "scrap"},
    {"tag": "Main.LastGap", "machine": "oip-conveyor-1", "name": "box_gap_s", "scale": 0.001, "unit": "s", "sample_on": "Main.GapSeq"},
    {"tag": "Main.JamAlarm", "machine": "oip-conveyor-1", "type": "Alarm", "text": "Conveyor jam at the photo eye"},
    {"tag": "Main.Strokes.CV", "machine": "oip-diverter-1", "type": "Count", "counter": "strokes"}
  ]
}
```

For MQTT, the source is `{"name": ..., "type": "mqtt", "broker": "mqtt://127.0.0.1:1883", "prefix": "oip"}`,
with an optional `username` and `"tls": true`; the password comes from `FOAMES_OIP_MQTT_PASSWORD`.
A username is accepted only with TLS (`mqtts://` or `"tls": true`) or for a broker on this
computer, so the password never crosses a network in the clear.

| Key | Meaning |
| --- | --- |
| `tag` | The variable's name as the simulator publishes it: `Main.GoodOut`, `Main.T1.Q`, `Main.Lane[3]` |
| `machine` | The FoaMES Machine's Source ID |
| `type` | `Measurement` (default), `Count`, `State`, `Alarm` or `Message` |
| `counter` | For a Count: `good`, `scrap`, or another name such as `strokes` |
| `states` | For a State: the program's value to `Running`, `Idle`, `Down`, `Setup` or `Unknown`. Keys compare as text, so `1`, `1.0` and `true` match `"1"` |
| `name`, `scale`, `offset`, `unit` | For a Measurement: its name in FoaMES (default the variable's last part), and `value * scale + offset` (a TIME in ms to seconds is `scale` 0.001) |
| `sample_on` | For a Measurement taken once per item: a variable that changes with every item, such as a sequence number. The measurement is sent each time it changes, even when two items give the same value |
| `text` | For an Alarm: the alarm text |
| `machine_code` | The Machine's Code, when it differs from its Source ID (used by `node-map` and `topology`) |
| `on_stop` | The state each State entry gets when the simulation stops: `Unknown` (default), or `null` for none |

## The rules it follows

- **Nothing while stopped.** A stopped simulator is not a stopped line, so the bridge sends no
  Down for it. Each State entry gets one `Unknown` when the simulation stops (so OEE counts that
  time as unknown, not as downtime), and every value is sent again after Play.
- **Counts are running totals.** FoaMES works out the delta. The simulator restarts its counts at
  0 on every Play; FoaMES counts a drop as zero, and the bridge logs it. Leave the Machine's
  Counter Rollover empty for a simulated machine, or FoaMES would count a restart as a wrap.
- **States only from the map.** A value not in `states` is skipped and logged.
- **On change.** A value is sent when it changes. An Alarm is sent when it turns true; a bad read
  between two true reads is not a new alarm.
- **Sampled measurements** are sent one snapshot after their `sample_on` variable changes, with
  the value read alongside it, or the value that arrived just after it if only that moved while
  the `sample_on` variable read the same. Two values published at once over MQTT can arrive in
  either order, and this pairs them correctly when three things hold: items are at least two polls
  apart (the example's boxes are 2 s apart and it polls every 0.5 s), each value arrives within
  one poll of its `sample_on` change, and the next item's value does not arrive while this item's
  sample is still held (before the poll after this item's `sample_on` change). Outside those
  limits a late or early value cannot be told from an exact repeat, and an item can carry its
  neighbour's value; poll faster. An unreadable `sample_on` confirms nothing, so the value read
  with the item stands.
- **Bad readings are skipped**: a value that is not a number, or that scales to infinity, is
  logged and left out without holding up the rest of the snapshot.
- **Ids** are `oip:<source>:<entry>:<snapshot time>`, so a retried post or a replayed capture
  stores nothing twice.

## Commands

```bash
python -m foames_open_industry check    --config line.json                  # what is read, from where
python -m foames_open_industry run      --config line.json --dry-run        # print events, post nothing
python -m foames_open_industry run      --config line.json --site https://foames.example.com
python -m foames_open_industry capture  --config line.json --out run.jsonl --duration 900
python -m foames_open_industry replay   --config line.json --capture run.jsonl --site https://foames-dev.example.com
python -m foames_open_industry node-map --config line.json                  # rows for the built-in OPC UA gateway
python -m foames_open_industry topology --config line.json --site https://foames.example.com --tenant "Demo"
```

`run` keeps going until stopped (or for `--duration` seconds); keep it under a supervisor for a
long demo. Secrets come from the environment: `FOAMES_WEBHOOK_SECRET` for events,
`FOAMES_API_KEY` and `FOAMES_API_SECRET` (a FoaMES Integration user) for the topology report.

The site must be `https://` (plain `http://` only to this computer), and the bridge follows no
redirects: give it the final address. `run` and `replay` exit 1 when FoaMES rejects an event for a
reason other than a duplicate id (an unknown or disabled Machine Source ID, for example), and log
each such event; duplicates after a retry or a second replay are normal and exit 0.

A **capture** is JSON Lines, one snapshot per line, holding only what changed:

```json
{"t":"2026-11-30T14:00:05.000Z","status":"running","values":{"Main.LineState":1,"Main.GoodOut":0}}
```

Times are kept to the microsecond when the snapshot had one (milliseconds otherwise), so a
replayed capture gives the same event ids as the live run.

Record one from a live run and replay it in tests, on a dev site, or in a demo where the simulator
cannot run.

## Topology

`topology` sends a collector report: the simulator's server as a **Connector** on the data
layer, each mapped variable as a **Signal** with a Data Flow link into it, and a **Read** binding
from each signal to its Machine (`machine:<code>`). Nothing is bound Write. Use a provider of
your own (the default is `open-industry-<source name>`). With `--retire-missing`, the report
also retires what that provider reported before and no longer lists; it is off by default,
because FoaMES retires by provider, so two configurations sharing one would retire each other's
signals. With the built-in gateway instead, FoaMES's own topology sync makes the signals from the
Node Map.

## The built-in OPC UA gateway

FoaMES's own gateway (`bench --site <site> execute foames.foames_mes.gateway.opcua.run`) can poll
the simulator with the rows `node-map` prints, security mode None. It cannot scale a TIME, sample
a measurement per item or send an alarm on its rising edge, so those entries are left out, and it
logs a read error for each node on every poll while the simulation is stopped. The bridge handles
all of these.

## Upstream version

The simulator is in early development, has no releases, and says an update may break things.
The bridge was checked against commit
[`69f40e8`](https://github.com/Open-Industry-Project/Open-Industry-Project/tree/69f40e81fa2327f6e209cb395a0c84cacce7e199);
build the desktop app from it for a repeatable setup. The bridge has been tested against stand-ins
that behave as the simulator's guides and source describe, not yet against a running simulator.

## Worked example

[examples/open-industry-sorting-line](../../../examples/open-industry-sorting-line/README.md): a
colour sorting line with a jam alarm, its Structured Text program, machines, tag map and a
synthetic capture.
