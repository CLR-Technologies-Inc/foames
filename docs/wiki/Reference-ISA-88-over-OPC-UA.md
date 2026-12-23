The ISA-88 procedural element states FoaMES reads, the FoaMES machine state each one counts as, and the OPC UA information model that publishes them. Guide and credits: [docs/isa-88-opcua.md](https://github.com/CLR-Technologies-Inc/foames/blob/main/docs/isa-88-opcua.md).

| # | State | Machine state | Commands accepted |
| --- | --- | --- | --- |
| 1 | Idle | Idle | Start |
| 2 | Running | Running | Pause, Hold, Stop, Abort |
| 3 | Complete | Idle | Reset |
| 4 | Pausing | Running | Hold, Stop, Abort |
| 5 | Paused | Idle | Resume, Hold, Stop, Abort |
| 6 | Holding | Down | Stop, Abort |
| 7 | Held | Down | Restart, Stop, Abort |
| 8 | Restarting | Running | Hold, Stop, Abort |
| 9 | Stopping | Down | Abort |
| 10 | Stopped | Down | Reset |
| 11 | Aborting | Down | none |
| 12 | Aborted | Down | Reset |

Automatic transitions: Running to Complete, Pausing to Paused, Holding to Held, Restarting to Running, Stopping to Stopped, Aborting to Aborted.

## Information model

| Type | Base | Members |
| --- | --- | --- |
| ProceduralStateMachineType | FiniteStateMachineType | 12 states with StateNumber, a transition per row above with TransitionNumber, FromState, ToState and HasCause, optional methods Start, Pause, Resume, Hold, Restart, Stop, Abort, Reset |
| ProceduralElementType (abstract) | BaseObjectType | StateMachine (mandatory), BatchID, ElementID (mandatory), RecipeID, EquipmentID, StartTime, EndTime (optional) |
| ProcedureType, UnitProcedureType, OperationType, PhaseType | ProceduralElementType | |

File: `docs/opcua/FoaMES.ISA88.NodeSet2.xml`, model URI `urn:foames:opcua:isa88`, version 1.0.0, requires the OPC UA base model 1.04.

## Functions

| Function | Returns |
| --- | --- |
| `foames.foames_mes.isa88.apply_command(state, command)` | The next state, or TransitionError |
| `foames.foames_mes.isa88.allowed_commands(state)` | The commands the state accepts |
| `foames.foames_mes.isa88.is_valid_change(previous, current)` | Whether a reported change is allowed (one missed transient state is accepted) |
| `foames.foames_mes.isa88.machine_state(state)` | The FoaMES machine state |
| `foames.foames_mes.isa88.state_map_text()` | A Machine Node Map state map for numeric or named state nodes |
| `foames.foames_mes.isa88.batch_events(observations)` | Process-mining events, one case per batch, with batch, unit and recipe objects |
