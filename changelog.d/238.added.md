ISA-88 batch phases over OPC UA: an OPC UA information model (NodeSet2) for procedures, unit procedures, operations and phases with the ISA-88 state machine and commands, published in docs/opcua.
The gateways accept ISA-88 state names (Held, Paused, Complete, Aborted and the rest) as machine states, and `isa88.state_map_text()` gives the state map for numeric state nodes.
`isa88.batch_events` turns a batch's phase history into process-mining events, one case per batch, ready for OCEL and XES export.
