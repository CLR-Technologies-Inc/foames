# ISA-88 batch phases over OPC UA

FoaMES reads the state of ISA-88 procedural elements (procedures, unit procedures, operations and phases) from a batch controller or PLC over OPC UA. A held phase stops the unit's OEE clock, a completed phase frees the unit, and a batch's phase history becomes a process-mining log. FoaMES publishes an OPC UA information model for this, so a controller vendor or integrator exposes phases in one shape that any OPC UA client reads.

| Part | Where |
| --- | --- |
| State model, commands, machine-state map, batch events | `foames/foames_mes/isa88.py` |
| OPC UA information model (NodeSet2) | `docs/opcua/FoaMES.ISA88.NodeSet2.xml`, built by `foames/foames_mes/isa88_nodeset.py` |
| Gateway aliases for ISA-88 state names | `foames/foames_mes/gateway/mapping.py` |

## The state model

ANSI/ISA-88.00.01-2010 (IEC 61512-1) defines procedural element states and the commands that change them. FoaMES uses these twelve states, numbered as in its information model:

| # | State | FoaMES machine state | How it is left |
| --- | --- | --- | --- |
| 1 | Idle | Idle | Start |
| 2 | Running | Running | completes to Complete; Pause, Hold, Stop, Abort |
| 3 | Complete | Idle | Reset |
| 4 | Pausing | Running | reaches Paused; Hold, Stop, Abort |
| 5 | Paused | Idle | Resume; Hold, Stop, Abort |
| 6 | Holding | Down | reaches Held; Stop, Abort |
| 7 | Held | Down | Restart; Stop, Abort |
| 8 | Restarting | Running | reaches Running; Hold, Stop, Abort |
| 9 | Stopping | Down | reaches Stopped; Abort |
| 10 | Stopped | Down | Reset |
| 11 | Aborting | Down | reaches Aborted |
| 12 | Aborted | Down | Reset |

The machine-state column drives OEE and the floor view. A phase that is executing counts as running. A phase waiting at a pause point or ready for the next batch counts as idle. A hold, stop or abort takes the unit out of production, so OEE charges it to availability. A site that counts holds differently overrides the map on its node row.

`isa88.apply_command(state, command)` returns the next state or refuses the command, and `isa88.allowed_commands(state)` lists the commands a state accepts. `isa88.is_valid_change(previous, current)` checks a reported change and accepts a jump over one transient state, because a polling gateway can miss it.

## The OPC UA information model

`FoaMES.ISA88.NodeSet2.xml` (model URI `urn:foames:opcua:isa88`, version 1.0.0) builds on the OPC UA base state machines (OPC 10000-16):

- **ProceduralStateMachineType** is a subtype of FiniteStateMachineType. It has the twelve states with their `StateNumber` (Idle is the initial state), a transition for every command and automatic completion with its `TransitionNumber`, and the optional methods Start, Pause, Resume, Hold, Restart, Stop, Abort and Reset, each the `HasCause` of its transitions.
- **ProceduralElementType** (abstract) holds a mandatory `StateMachine` of that type and the properties `BatchID`, `ElementID`, `RecipeID`, `EquipmentID` (the unit's ISA-95 equipment ID, the same ID the [B2MML connector](isa-95.md) exchanges), `StartTime` and `EndTime`.
- **ProcedureType**, **UnitProcedureType**, **OperationType** and **PhaseType** are its subtypes.

Load the file into an OPC UA server or modelling tool (UaModeler, the OPC Foundation ModelCompiler, open62541's nodeset compiler or asyncua's `import_xml`). After changing the state model, rebuild the file with `python -m foames.foames_mes.isa88_nodeset > docs/opcua/FoaMES.ISA88.NodeSet2.xml`; a test holds the two together.

## Reading phases into FoaMES

1. Create a Machine for each unit, with the unit's ISA-95 equipment ID as its code.
2. In **Machine Data Settings**, add a Machine Node Map row with event type **State** and the node of the phase's `StateMachine/CurrentState/Id`, or of the PLC integer or string that holds the state.
3. For a numeric node, paste the output of `isa88.state_map_text()` into the row's state map. It maps 1–12 and the twelve names to FoaMES machine states. A node that reports the state names needs no map: the gateways accept Idle, Running, Complete, Pausing, Paused, Holding, Held, Restarting, Stopping, Stopped, Aborting and Aborted as states.

The OPC UA gateway then records a State event each time the phase changes state ([Send machine data](wiki/How-to-Send-machine-data.md)).

## Batch history as a process-mining log

`isa88.batch_events(observations)` turns a run of `PhaseObservation(batch_id, element, state, timestamp, unit, recipe)` into process-mining events. Each batch is one case and each element an activity. Entering Running from Idle starts the activity, and Complete completes it. A hold, stop or abort becomes its own activity (`Charge held`) from entry to exit. Every event names the batch, unit and recipe as objects, so the log exports to OCEL 2.0 and XES with `foames.foames_process_mining` ([Process mining](process-mining.md)). Changes the state model does not allow stay in the log, marked `isa88_valid: False`, so conformance checks see them. Each unit keeps its own history, so two units that run a phase of the same name in one batch stay apart. The event log orders equal timestamps start first, so when one element reports several changes at the same instant (a hold turning straight into a stop, then a reset), each start moves one microsecond past the completion before it and later events never sort ahead of it. Exported logs keep the element's own sequence.

## Credits

- ISA-88 (ANSI/ISA-88.00.01-2010, IEC 61512-1) and the OPC UA specifications are the sources of the state names and base types. This page describes the FoaMES model in its own words and reproduces neither.
- Petri Kannisto and David Hästbacka, with their co-authors, set out plant-wide information exchange for process plants: D. Hästbacka, P. Kannisto and M. Vilkko, "Information Models and Information Exchange in Plant-wide Monitoring and Control of Industrial Processes", IC3K 2018 (KMIS), pp. 216–222, doi:10.5220/0006960602160222; and P. Kannisto, D. Hästbacka, T. Gutiérrez, O. Suominen, M. Vilkko and P. Craamer, "Plant-wide interoperability and decoupled, data-driven process control with message bus communication", *Journal of Industrial Information Integration* 26 (2022) 100253.
- J. Virta, I. Seilonen, A. Tuomi and K. Koskinen, "SOA-Based Integration for Batch Process Management with OPC UA and ISA-88/95", IEEE ETFA 2010, doi:10.1109/ETFA.2010.5641286, brought ISA-88 batch management onto OPC UA.
