# Colour sorting line in the Open Industry Project simulator

This example runs a small simulated line and watches it with FoaMES: a belt carries green and
red boxes past a colour sensor, a diverter pushes the red ones onto a reject spur, and a photo
eye trips a jam alarm when a box stops on the belt. FoaMES reads the line's PLC variables through
the read-only bridge in [`bridges/open_industry`](../../bridges/open_industry/README.md) and shows
them as it shows a real line: machine states and OEE, good and scrap counts, an SPC chart, a jam
alarm, a maintenance counter and the topology graph.

The line runs in the [Open Industry Project](https://github.com/Open-Industry-Project/Open-Industry-Project)
simulator (MIT License, Copyright (c) 2024-present, Automation Standard LLC and Contributors), a
free warehouse and manufacturing simulator with physics and a built-in IEC 61131-3 PLC. FoaMES
contains none of its code and is not affiliated with it. It is used here only through the
interfaces it publishes: its OPC UA server and its MQTT publisher.

Everything in this example is simulated. The line, its rates and its faults are made up, and
nothing here claims how a real sorter performs.

## What is here

| File | What it is |
| --- | --- |
| [`program.st`](program.st) | The line's PLC program (`PROGRAM Main`, Structured Text), written for this example. Paste it into the simulator's PLC panel. |
| [`../../bridges/open_industry/examples/sorting-line.json`](../../bridges/open_industry/examples/sorting-line.json) | The bridge's tag map, reading the simulator's OPC UA server. |
| [`../../bridges/open_industry/examples/sorting-line-mqtt.json`](../../bridges/open_industry/examples/sorting-line-mqtt.json) | The same tag map, reading the simulator's MQTT publisher instead. |
| [`../../bridges/open_industry/examples/sorting-line-capture.jsonl`](../../bridges/open_industry/examples/sorting-line-capture.jsonl) | A **synthetic** twelve-minute capture of the same variables, made by `make_capture.py` beside it, for running the example without the simulator. |

## Which simulator version

The project is in early development, has no tagged releases yet, and says an update may break
things. The bridge was written and checked against commit
[`69f40e8`](https://github.com/Open-Industry-Project/Open-Industry-Project/tree/69f40e81fa2327f6e209cb395a0c84cacce7e199)
(30 November 2026), which is also `UPSTREAM_COMMIT` in the bridge. Build the desktop app from that
commit for a repeatable demo (the steps are in its `apps/desktop/README.md`). The project's
installers update themselves to the latest version, which will usually work, but is not what was
checked.

## 1. Build the scene

The OPC UA server and every PLC protocol need the **desktop app** (Windows or Linux): a browser
tab cannot open a port. A browser tab can still run the line and publish it over MQTT through a
broker's WebSocket listener; see step 3.

Start a new scene and place these parts from the library, left to right along one belt (+X is
downstream). Select each part and type its tags in the **Comms** group of the Inspector:

| Part | Where | Comms field | Type in |
| --- | --- | --- | --- |
| Box Spawner (infeed) | over the start of the belt | Run tag | `Main.Infeed` |
| | | Colours (cycle list) | green, then red; tick **Random order** so about one box in two is red, or add more greens for fewer rejects |
| Belt Conveyor, about 5 m | the main belt | Run tag | `Main.BeltRun` |
| | | Running tag | `Main.BeltRunning` |
| Diffuse Sensor (jam eye) | across the belt at about 2 m | Presence tag | `Main.Eye` |
| Color Sensor | across the belt at about 3.5 m | Colors | the same green and red, in that order |
| | | Color code tag | `Main.ColorCode` |
| Diffuse Sensor (diverter eye) | at the diverter, within 0.5 m after the colour sensor | Presence tag | `Main.DivertEye` |
| Diverter | beside the belt at about 4 m, pushing across it | Extend tag | `Main.Divert` |
| Spur or Roller Conveyor | from the diverter's far side | (none) | |
| Despawner (good outfeed) | at the end of the main belt | Throughput count tag | `Main.GoodOut` |
| Despawner (reject) | at the end of the spur | Throughput count tag | `Main.RejectOut` |

Add a Push Button or two for Start, Stop and Reset if you like, or set them from the PLC panel's
watch table. Keep the colour sensor and the diverter eye close together: the program remembers one
pending reject at a time, which holds while boxes are about 2 m apart, as they are at the
spawner's default feed on a 1 m/s belt.

## 2. Load the program

Open the PLC panel, replace whatever is in its code editor with [`program.st`](program.st), and
check that the panel reports no errors. Press **Play**, then set `Start` true and back to false.
The belt and the infeed start, red boxes go to the reject spur, and the counts climb.

To see the jam handling, drag a box so that it sticks at the jam eye, or hold one there: after
2 s `JamAlarm` latches, the belt and infeed stop, and `LineState` reads 2. Clear the box, set
`Reset`, then `Start`.

## 3. Publish the line

Open **Simulation > Controller Properties…** and leave **Runs on** at *This simulator*. Then
either:

- **OPC UA server** (desktop app): tick *Publish the program's variables*. The default port is
  4843. Leave *Reachable from the network* off when the bridge runs on the same computer. The
  status line reads `Serving opc.tcp://127.0.0.1:4843`. Each variable is the node
  `ns=1;s=Main.<name>`, and every value reads BadOutOfService until Play.
- **MQTT publisher** (desktop app or browser tab): start a broker (Mosquitto, for example), set
  the broker address and the topic `oip`, and tick *Publish the program's variables*. Each
  variable is the topic `oip/tags/Main/<name>`, and `oip/status` says `running`, `stopped` or
  `offline`. A browser tab needs the broker's WebSocket listener; the bridge still connects to the
  broker's plain MQTT port.

The simulator's OPC UA server offers only security policy None with an anonymous login, and a
client may write the operator variables (`Start`, `Stop`, `Reset`). Keep it on loopback or a
closed test network. The bridge itself never writes.

## 4. Create the machines in FoaMES

Create two Machines. Their Source ID is what the bridge sends as `machine`:

| Code and Source ID | Title | Settings |
| --- | --- | --- |
| `oip-conveyor-1` | Sorting conveyor (simulated) | **Ideal Cycle Time** 2 s (one box every 2 s at rated speed). Leave **Counter Rollover** empty: the simulator restarts its counts at 0 on every Play, and FoaMES must count that as a reset, not a wrap. |
| `oip-diverter-1` | Reject diverter (simulated) | none |

Create **Telemetry Collector Settings** with the Machine Events audience, allow the three source ids
above, and give its unique **Webhook Secret** to the bridge. For the topology report, create an API
key for a user with the **FoaMES Integration** role.

## 5. Run the bridge

On the computer that runs the simulator (or any host that reaches it and the FoaMES site):

```bash
pip install "./bridges/open_industry[opcua]"        # or [mqtt]
cd bridges/open_industry
python -m foames_open_industry check --config examples/sorting-line.json
python -m foames_open_industry run   --config examples/sorting-line.json --dry-run --duration 30

export FOAMES_WEBHOOK_SECRET=...
python -m foames_open_industry run   --config examples/sorting-line.json --site https://foames.example.com

export FOAMES_API_KEY=... FOAMES_API_SECRET=...
python -m foames_open_industry topology --config examples/sorting-line.json --site https://foames.example.com --tenant "Demo"
```

With MQTT, use `examples/sorting-line-mqtt.json` instead. To keep a recording for later demos or
tests, run `python -m foames_open_industry capture --config examples/sorting-line.json --out
my-run.jsonl --duration 900` while the line runs.

### Without the simulator

The synthetic capture runs the same twelve minutes every time: a start, a jam at 6:00 cleared at
7:00, a slower belt from 9:00 and a Stop and Play at 11:00. Its timestamps are fixed on
30 November 2026, so post it to a dev site, not one whose OEE you care about.

```bash
python -m foames_open_industry replay --config examples/sorting-line.json \
  --capture examples/sorting-line-capture.jsonl --dry-run | head
python -m foames_open_industry replay --config examples/sorting-line.json \
  --capture examples/sorting-line-capture.jsonl --site https://foames-dev.example.com
```

Replaying twice stores nothing twice: every event's id comes from the source, the tag map entry
and the snapshot time.

## 6. What FoaMES shows

| Where | What you see |
| --- | --- |
| Machine and Floor View | `oip-conveyor-1` Running, Down during a jam, and Unknown while the simulation is stopped (a stopped simulator is not a stopped line, so the bridge never reports Down for it). |
| OEE (daily, or per shift with a Shift Pattern) | Availability from the states, performance from good plus scrap against the 2 s ideal cycle, quality from `good` and `scrap`. |
| Alarms | One *Conveyor jam at the photo eye* alarm per jam, sent when `JamAlarm` latches. |
| SPC Control Chart report | `box_gap_s` on `oip-conveyor-1`, the time between boxes at the diverter. The jam shows as one point far above the upper limit, and the slower belt as a run of points above the centre line. With a baseline from earlier runs, the hourly suggestion run turns these into Agent Suggestions. |
| Maintenance Plan | A plan on `oip-diverter-1` with Trigger *Count*, Counter `strokes` and an interval such as 500 counts the diverter's strokes toward its next service. |
| Topology | The simulator as a Connector on the data layer, a Signal per variable flowing into it, each bound (Read) to its machine. Nothing is bound Write. |

## Using FoaMES's own OPC UA gateway instead

For a quick look without the bridge, FoaMES's built-in OPC UA gateway can poll the simulator.
`python -m foames_open_industry node-map --config examples/sorting-line.json` prints the rows for
the Node Map in Machine Data Settings (endpoint `opc.tcp://127.0.0.1:4843`, security mode None).
It leaves out what the built-in gateway cannot do: the scaled, per-box `box_gap_s` and the jam
alarm on its rising edge. The built-in gateway also logs a read error for every node on every poll
while the simulation is stopped, because the simulator then reads BadOutOfService. Use the bridge
for anything beyond a first look.

## Making it look like a plant

The simulator draws its own parts. For screenshots and demos it can also import 3D models: its
part authoring guide lists STEP and OpenUSD among the formats it reads. [FabKit](https://fabkit.web.app/)
publishes free, resizable factory assets in OpenUSD and FBX with fictional brands, under
CC BY 4.0. If you use any, credit them as that license asks (the asset's title and author, a link
to it and to the license, and whether you changed it), keep them out of this repository, and
fetch them yourself. This example does not depend on them.

## Credits

- Open Industry Project, MIT License, Copyright (c) 2024-present, Automation Standard LLC and
  Contributors. The scene parts, the PLC runtime, the OPC UA server and the MQTT publisher are
  theirs; `program.st`, the tag map and the bridge are FoaMES's, under Apache-2.0.
- FabKit assets, if you add them, are CC BY 4.0 and credited by you as above.
