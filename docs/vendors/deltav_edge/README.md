# Emerson DeltaV Edge

The DeltaV Edge adapter connects FoaMES to a DeltaV Edge node, Emerson's read-only edge replica
of a DeltaV system. The Edge publishes the plant's control hierarchy, cached parameter values,
alarms, events and batch events over standard interfaces; FoaMES reads them through the Edge's
REST API. **The Edge has no write API** — every interface Emerson documents (REST, OPC UA, MQTT,
NATS) is read-only — so this adapter resolves references and serves reads, and there is no
outbox and nothing for read-only mode to gate.

| Direction | What | How |
| --- | --- | --- |
| FoaMES reads DeltaV Edge | Resolve External References: graph entities (equipment, areas, control modules, parameters) | The `graph` endpoint, by entity id or `{system}/{path}` |
| Users and agents read DeltaV Edge | Parameter values, history, alarms, events, batch events | The whitelisted methods in `reads.py` and the `foames_deltav_edge_*` MCP tools |
| Machines report live values | Not through this adapter | The Edge's MQTT/NATS stream or its OPC UA server feeds the existing FoaMES gateways |

The adapter is written from Emerson's public DeltaV Edge developer guide (the `EmersonDeltaV/deltav-edge`
repository on GitHub, MIT licensed) and uses the Python standard library only. No Emerson SDK or
API metadata is included in this repository.

## What the adapter knows, and what you tell it

The Edge API has four endpoints, all reads:

| Endpoint | Serves |
| --- | --- |
| `graph/{entity_id}` or `graph?path={system}/{path}` | One entity's properties (`p=`) and relationships (`r=`); `p=1`/`r=1` for everything |
| `history/{param_id}?p={field}` or `history?path=...&p={field}` | Cached parameter values, with `StartTime`/`EndTime`, `Aggregation` and `Interval` |
| `ae` | Cached alarms and events, paged with `PS`/`PN`, filterable by any property (`Level`, `module`, ...) |
| `batchevent` | Cached batch events, paged the same way |

Sign-in is a bearer token from `Login/GetAuthToken/profile` (a DeltaV Edge profile user) or
`Login/GetAuthToken/activedirectory` (an Active Directory user), sent as form fields; tokens
last about a day and the client renews them.

Which graph objects count as which FoaMES reference is yours to say. The defaults are the
correspondences that are defensible without knowing your system:

| Reference Type | Default entity kinds |
| --- | --- |
| Asset | Equipment Module, Unit Module |
| Location | Area, Process Cell |
| Workstation | Control Module |

Everything else — including DeltaV's batch **Operation**, which is a procedural step and not a
routing operation — is unmapped until you add an **Entity Mapping** row: the reference type, the
comma-separated entity kinds that count (empty accepts any), and the label field. An External
Reference's External ID is either a numeric entity id or a path; the System Name is prepended to
paths that do not already start with it.

## Setup checklist

| Step | Where | Done when |
| --- | --- | --- |
| 1. A DeltaV Edge profile user set to **Available** for the REST API (or an AD account), and the Edge node's address | DeltaV Edge Manager | You can sign in and `https://<edge>/edge/api/v1/graph` answers |
| 2. Fill in **DeltaV Edge Settings**: Edge URL, Method, User Name, Password, System Name | FoaMES | The form saves |
| 3. Press **Test Connection** | FoaMES | "Connected to ..." is shown (fetches a token, reads the graph root) |
| 4. Add **Entity Mappings** for reference types the defaults do not cover | FoaMES | An External Reference of each type resolves |
| 5. Tick **Enabled**; set **Default ERP System** to `DELTAV_EDGE` in FoaMES Settings only if the Edge is where new references should point | FoaMES | New references resolve against the Edge |
| 6. For live machine values, point a gateway at the Edge's MQTT/NATS stream or OPC UA server | FoaMES gateways | Machine events arrive through the normal ingest path |

If the Edge certificate comes from a private CA, put the PEM file's path on the server in
**CA Bundle Path**. The Edge URL must be `https://`; plain HTTP would carry the credentials
unencrypted.

## Reading DeltaV Edge

The whitelisted methods (desk, API and the MCP tools `foames_deltav_edge_*`) need read permission
on DeltaV Edge Settings:

- `get_entity(target)` — one graph entity by id or path, properties and relationships.
- `get_parameter_value(target, field)` — runtime fields of a parameter (`CV` current value,
  `ST` status; default `CV`).
- `get_history(target, field, start_time, end_time, aggregation, interval)` — cached values over
  a window.
- `list_alarms(start_time, end_time, level, module, page_size, page)` and
  `list_batch_events(...)` — the cached feeds, paged.

`target` is an entity id (digits) or a path; the System Name qualifies paths that lack it.

## Licensing and terms

The adapter is Apache-2.0 and written from Emerson's public documentation. The `deltav-edge`
developer-guide repository is MIT licensed; FoaMES contains none of its code. Using the Edge API
requires a licensed DeltaV Edge environment — each site brings its own. See
[../../vendor-interoperability.md](../../vendor-interoperability.md) for the record of what was
read and what remains unverified; live connectivity against a real Edge node is a deployment
gate recorded there, not a claim made by this adapter.
