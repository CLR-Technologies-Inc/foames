# AGENTS.md: the Emerson DeltaV Edge adapter

Read this when you work in `foames/foames_adapters/deltav_edge/` or on the DeltaV Edge DocTypes under `foames/foames_adapters/doctype/`. The rules that hold for every adapter are in [../AGENTS.md](../AGENTS.md), the project-wide rules are in the root [AGENTS.md](../../../AGENTS.md), and the human guide is [docs/vendors/deltav_edge/](../../../docs/vendors/deltav_edge/README.md).

## What it is

A remote, **read-only** adapter, registered under the key `DELTAV_EDGE` (`adapter.py`, class `DeltaVEdgeAdapter`). DeltaV Edge is Emerson's edge replica of a DeltaV system; its REST API serves the control hierarchy (`graph`), cached parameter history (`history`), and cached alarms/events (`ae`) and batch events (`batchevent`), all under `https://{edge}/edge/api/v1/`. The Edge offers no write API, so this adapter has no outbox and nothing passes the write gate.

The site configures one **DeltaV Edge Settings** single DocType: Edge URL, sign-in method (DeltaV Edge profile or Active Directory), credentials, the DeltaV system name that qualifies graph paths, and entity mappings. The DeltaV Edge read methods in `reads.py` (also on the MCP server) expose the same API to users and agents.

## Package map

Modules that import nothing from Frappe, tested without a site: `rest.py` (the REST client: token auth, graph/history/ae/batchevent, error classification), `entities.py` (which graph entity kinds each kernel reference type resolves to, plus tolerant extraction of kind, label, id and path from a graph answer), `fake.py` (a scripted stand-in for an Edge node) and the `test_*.py` files.

Frappe side: `adapter.py` (the registered class) and `reads.py` (whitelisted reads and `mcp_tools`).

DocTypes in `foames/foames_adapters/doctype/`: `deltav_edge_settings` (with the child table `deltav_edge_entity_mapping`). There is no outbox DocType.

## Rules specific to this adapter

- **Written from Emerson's public documentation only.** `rest.py` and `entities.py` follow the DeltaV Edge developer guide Emerson publishes in the `EmersonDeltaV/deltav-edge` repository (MIT licensed). Do not copy the C# SDK, the watch-it samples or any API metadata; where the guide does not fix a detail — the token response's field name, the graph answer's JSON shape — the code parses tolerantly and says so. Verify against a real Edge node at deployment; that check is a release gate, not a blocker for synthetic development.
- **Read-only by design.** Do not add a write path: the Edge API has none. Live process values arrive through the existing gateways (MQTT/NATS publish channels or OPC UA), not through this adapter.
- **Credentials** are a Password field on DeltaV Edge Settings, read with `get_password`; never logged.
- **No guessed entity defaults beyond the defensible three.** `DEFAULT_ENTITIES` maps Asset to Equipment/Unit Module, Location to Area/Process Cell and Workstation to Control Module. DeltaV's batch "Operation" is a procedural step, not a routing operation — it is deliberately unmapped. A site maps anything else in DeltaV Edge Settings; do not add defaults without checking the graph's entity kinds.

## Hooks, entry points and endpoints

| Item | Detail |
| --- | --- |
| `foames_erp_adapters` | `foames.foames_adapters.deltav_edge.adapter.DeltaVEdgeAdapter` |
| `foames_mcp_tools` | `foames.foames_adapters.deltav_edge.reads.mcp_tools` |
| Document method | `DeltaV Edge Settings.test_connection` |
| Whitelisted reads | `reads.get_entity`, `get_parameter_value`, `get_history`, `list_alarms`, `list_batch_events`; they need read on DeltaV Edge Settings |

## Adding a reference type

Add a DeltaV Edge Entity Mapping row on DeltaV Edge Settings: the reference type, the comma-separated entity kinds that count (empty accepts any), and the label field. A new *kernel* reference type also needs the Select options on DeltaV Edge Entity Mapping extended, together with `REFERENCE_TYPES` and External Reference (see [../AGENTS.md](../AGENTS.md)).

## Tests

`test_rest.py`, `test_entities.py` and `test_adapter.py` run without a site against `fake.py`; `doctype/deltav_edge_settings/test_deltav_edge_settings.py` is a site test (`IntegrationTestCase`) covering the settings validation, the registry entry and the connection. There is no Emerson system in the tests.
