# foames-open-industry

Read-only bridge from the [Open Industry Project](https://github.com/Open-Industry-Project/Open-Industry-Project) simulator (MIT) to FoaMES: it reads the variables of the PLC program running in the simulator, from its OPC UA server or its MQTT publisher, and posts them as machine events through the signed machine-event webhook. It can also send a topology report and print Node Map rows for FoaMES's own OPC UA gateway. Standard library only; `asyncua` or `paho-mqtt` is needed only for the live source you use.

The guide, with the tag map and what each event feeds, is [docs/vendors/open_industry/](../../docs/vendors/open_industry/README.md). A worked example, a colour sorting line, is in [examples/open-industry-sorting-line/](../../examples/open-industry-sorting-line/README.md).

```bash
pip install ".[opcua]"             # or .[mqtt]; nothing extra to replay a capture
export FOAMES_WEBHOOK_SECRET=...
python -m foames_open_industry check  --config examples/sorting-line.json
python -m foames_open_industry run    --config examples/sorting-line.json --dry-run --duration 30
python -m foames_open_industry replay --config examples/sorting-line.json --capture examples/sorting-line-capture.jsonl --dry-run
python -m unittest discover -s tests -v
```

Written and checked against simulator commit `69f40e81fa2327f6e209cb395a0c84cacce7e199` (`UPSTREAM_COMMIT`); the project has no releases yet.

Licensed under the Apache License, Version 2.0, like FoaMES. It contains none of the simulator's code and uses only the interfaces the simulator publishes. `examples/sorting-line-capture.jsonl` is synthetic, made by `examples/make_capture.py`, not recorded from the simulator.
