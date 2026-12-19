**Goal:** feed FoaMES live machine data from a simulated line, without hardware, for a demo, development or agent tests, and without FoaMES writing anything to the simulator.

**You need:** the [Open Industry Project](https://github.com/Open-Industry-Project/Open-Industry-Project) simulator (free, MIT; its desktop app for OPC UA, or a browser tab plus an MQTT broker), a FoaMES site, a **Telemetry Collector Settings** credential allowing only the simulated Machines, and Python 3.10 or later where the bridge runs. With no simulator at all, a synthetic capture replays the same line.

## Steps

1. Build the example line and load its program: follow [examples/open-industry-sorting-line](https://github.com/CLR-Technologies-Inc/foames/blob/main/examples/open-industry-sorting-line/README.md), steps 1 and 2. It is a colour sorting belt with a diverter and a jam alarm, in Structured Text.
2. In the simulator, open **Simulation > Controller Properties…** and tick *Publish the program's variables* under **OPC UA server** (port 4843) or **MQTT publisher** (topic `oip`).
3. In FoaMES, create the Machines `oip-conveyor-1` (Ideal Cycle Time 2 s, Counter Rollover empty) and `oip-diverter-1`, with those codes as their Source IDs.
4. Install the bridge and check it:

   ```bash
   pip install "./bridges/open_industry[opcua]"
   cd bridges/open_industry
   python -m foames_open_industry check --config examples/sorting-line.json
   python -m foames_open_industry run   --config examples/sorting-line.json --dry-run --duration 30
   ```

   For MQTT, install `"./bridges/open_industry[mqtt]"` and use `examples/sorting-line-mqtt.json` in
   place of `examples/sorting-line.json` here and below.

5. Run it against the site in its own terminal (it keeps going until stopped with Ctrl+C):

   ```bash
   export FOAMES_WEBHOOK_SECRET=...
   python -m foames_open_industry run --config examples/sorting-line.json --site https://foames.example.com
   ```

   In a second terminal, send the topology once:

   ```bash
   cd bridges/open_industry
   export FOAMES_API_KEY=... FOAMES_API_SECRET=...
   python -m foames_open_industry topology --config examples/sorting-line.json --site https://foames.example.com
   ```

6. Press **Play** and start the line in the simulator.

## Without the simulator

```bash
python -m foames_open_industry replay --config examples/sorting-line.json \
  --capture examples/sorting-line-capture.jsonl --site https://foames-dev.example.com
```

The capture is synthetic (made by `examples/make_capture.py`), twelve minutes on 30 November 2026 with a jam, a slowdown and a restart. Use a dev site.

## Check the result

- The Floor View shows `oip-conveyor-1` Running, Down during a jam, and Unknown while the simulation is stopped.
- OEE shows availability, performance against the 2 s ideal cycle, and quality from `good` and `scrap`.
- The SPC Control Chart report charts `box_gap_s`; a jam is one point far above the upper limit.
- The topology graph shows a Signal for each variable, bound Read to its machine.

The simulator's OPC UA server is unsecured (security policy None, anonymous). Keep it on loopback or a closed test network. All options, the tag map keys and the rules the bridge follows are in [docs/vendors/open_industry](https://github.com/CLR-Technologies-Inc/foames/blob/main/docs/vendors/open_industry/README.md).
