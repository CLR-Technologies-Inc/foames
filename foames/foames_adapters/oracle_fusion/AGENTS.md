# AGENTS.md: the Oracle Fusion adapter

Read this when you work in `foames/foames_adapters/oracle_fusion/` or on the Oracle Fusion DocTypes under `foames/foames_adapters/doctype/`. The rules that hold for every adapter are in [../AGENTS.md](../AGENTS.md), the project-wide rules are in the root [AGENTS.md](../../../AGENTS.md), and the human guide is [docs/vendors/oracle_fusion/](../../../docs/vendors/oracle_fusion/README.md).

## What it is

A remote, **read-only** adapter, registered under the key `ORACLE_FUSION` (`adapter.py`, class `OracleFusionAdapter`). It talks to Oracle Fusion Cloud SCM's REST resources at `https://{pod}/fscmRestApi/resources/{version}/{resource}` — items, discrete work orders and their operations out of the box. The pod's pod name, the REST resource version (default `11.13.18.05`), and the authentication are site data on **Oracle Fusion Settings**: a single DocType with Instance URL, REST Resource Version, Authentication (`oauth2` client credentials against the pod's IDCS token endpoint, or `basic` with an integration user), credentials, a CA bundle path and entity mappings. The Oracle Fusion read methods in `reads.py` (also on the MCP server) expose items, work orders and work order operations to users and agents.

An External Reference's `external_id` is the resource's key value(s), `|`-separated — an Item is `ORGANIZATION_CODE|ITEM_NUMBER`, a Work Order is `ORGANIZATION_CODE|WORK_ORDER_NUMBER`, and a Job Card is `ORGANIZATION_CODE|WORK_ORDER_NUMBER|OPERATION_SEQUENCE_NUMBER` resolved through the parent work order's child collection (`workOrders/{WorkOrderId}/child/WorkOrderOperation`). More than one matching record is an error, never a silent first match.

## Package map

Modules that import nothing from Frappe, tested without a site: `rest.py` (the REST client: OAuth2 client-credentials or HTTP Basic, `q` finders, pagination, error classification), `entities.py` (the `EntitySpec` record shapes — key fields, label fields, an optional site `q` restriction — and the default mappings), `fake.py` (a scripted stand-in for a Fusion pod) and the `test_*.py` files. `foames/foames_adapters/rest_transport.py` is the shared urllib transport and `Response` type the REST adapters use.

Frappe side: `adapter.py` (the registered class) and `reads.py` (whitelisted reads and `mcp_tools`).

DocTypes in `foames/foames_adapters/doctype/`: `oracle_fusion_settings` (with the child table `oracle_fusion_entity_mapping`). There is no outbox DocType.

## Rules specific to this adapter

- **Read-only by design, and stay that way for now.** The Fusion REST API accepts writes, but nothing here may POST/PUT/PATCH/DELETE a resource. A write path is a separate, gated decision (the write gate, an outbox, `Pending Write`) — see [docs/vendors/oracle_fusion/README.md](../../../docs/vendors/oracle_fusion/README.md) before proposing one.
- **Written from Oracle's public documentation only.** `rest.py` and `entities.py` use the resource paths, `q` finder syntax and field names Oracle publishes; the UPL-licensed `fusion-scm-nodes` samples informed the design but no code or API metadata is copied. Where the public material does not fix a detail — a pod's exact resource set, field spellings — the code reads tolerantly and the site overrides through Entity Mapping rows. Verify against a real pod at deployment; that check is a release gate, not a blocker for synthetic development.
- **Oracle's website terms bar automated reading.** A person reads docs.oracle.com and the Oracle Cloud agreements; agents must not fetch them. Keep it that way.
- **Credentials** are Password fields on Oracle Fusion Settings (`Client Secret`, `Password`), read with `get_password`; never logged. The OAuth token lives in memory only.
- **No guessed entity defaults beyond the defensible three.** `DEFAULT_ENTITIES` maps Item to `itemsV2` (`OrganizationCode|ItemNumber` — Fusion keeps one item row per inventory organization, so the number alone is not unique), Work Order to `workOrders` (`OrganizationCode|WorkOrderNumber`) and Job Card to the `WorkOrderOperation` child collection under `workOrders` (`OrganizationCode|WorkOrderNumber|OperationSequenceNumber`; the leading parts find the parent, its `WorkOrderId` goes into the child path). A site maps anything else in Oracle Fusion Settings; do not add defaults without checking the pod's resource metadata.

## Hooks, entry points and endpoints

| Item | Detail |
| --- | --- |
| `foames_erp_adapters` | `foames.foames_adapters.oracle_fusion.adapter.OracleFusionAdapter` |
| `foames_mcp_tools` | `foames.foames_adapters.oracle_fusion.reads.mcp_tools` |
| Document method | `Oracle Fusion Settings.test_connection` |
| Whitelisted reads | `reads.get_item`, `list_items`, `get_work_order`, `list_work_orders`, `list_work_order_operations`, `get_work_order_operation`; they need read on Oracle Fusion Settings |

## Adding a reference type

Add an Oracle Fusion Entity Mapping row on Oracle Fusion Settings: the reference type, the Fusion resource name, the comma-separated key fields (in `external_id` order), optional label fields, an optional `q` restriction, and for a child collection the Parent Entity, Parent Key Fields (the leading `external_id` parts) and Parent Id Field. A new *kernel* reference type also needs the Select options on Oracle Fusion Entity Mapping extended, together with `REFERENCE_TYPES` and External Reference (see [../AGENTS.md](../AGENTS.md)).

## Tests

`test_rest.py`, `test_entities.py` and `test_adapter.py` run without a site against `fake.py`; `doctype/oracle_fusion_settings/test_oracle_fusion_settings.py` is a site test (`IntegrationTestCase`) covering the settings validation, the registry entry and the connection. There is no Oracle system in the tests.
