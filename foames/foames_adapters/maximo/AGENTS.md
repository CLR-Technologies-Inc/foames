# AGENTS.md: the IBM Maximo adapter

Read this when you work in `foames/foames_adapters/maximo/` or on the Maximo DocTypes under `foames/foames_adapters/doctype/`. The rules that hold for every adapter are in [../AGENTS.md](../AGENTS.md), the project-wide rules are in the root [AGENTS.md](../../../AGENTS.md), and the human guide is [docs/vendors/maximo/](../../../docs/vendors/maximo/README.md).

## What it is

A remote, **read-only** adapter, registered under the key `MAXIMO` (`adapter.py`, class `MaximoAdapter`). Maximo Manage (IBM's enterprise asset-management system, including Maximo Application Suite deployments) exposes a REST/JSON API built on OSLC: collections of *object structures* (`mxapiasset`, `mxapiitem`, `mxapiwodetail`, ...) under `{base}/oslc/os/{structure}`, filtered with `oslc.where`, `oslc.select`, `oslc.orderBy` and `oslc.pageSize`. The site configures one **Maximo Settings** single DocType: the context root URL, the authentication, and entity mappings. The Maximo read methods in `reads.py` (also on the MCP server) expose the same API to users and agents.

## Package map

Modules that import nothing from Frappe, tested without a site: `client.py` (the OSLC/REST client: apikey and maxauth headers, oslc query parameters, member/href handling, error classification), `entities.py` (which object structure each kernel reference type resolves to, its key fields and label fields), `fake.py` (a scripted stand-in for a Maximo server) and the `test_*.py` files.

Frappe side: `adapter.py` (the registered class) and `reads.py` (whitelisted reads and `mcp_tools`).

DocTypes in `foames/foames_adapters/doctype/`: `maximo_settings` (with the child table `maximo_entity_mapping`). There is no outbox DocType.

## Rules specific to this adapter

- **Written from IBM's public documentation only** (ibm.com/docs/en/maximo-manage: authentication, selecting, sorting and paging, the object-structure tables). Do not copy IBM SDKs, Swagger output or payloads from a customer system; where the docs do not fix a detail — exact member shapes per structure — the code parses tolerantly and says so. Verify against a real server at deployment; that check is a release gate, not a blocker for synthetic development.
- **Read-only by design.** Do not add a write path: reference resolution and the whitelisted reads are GETs only.
- **Authentication is stateless.** `apikey` (the mode Maximo Manage supports) or `maxauth` (base64 `user:password`, older Manage). BASIC and FORM logins need session cookies; they are deliberately unsupported — a site needing them uses an API key or MAXAUTH. Credentials live in Password fields, read with `get_password`; never logged.
- **No `oslc.select` on reference lookups.** Attribute names differ per object structure and a wrong select fails the whole query; lookups fetch the full record through the member `href` instead.
- **No guessed structure defaults beyond the defensible three.** `DEFAULT_ENTITIES` maps Asset→`mxapiasset` (`assetnum`), Item→`mxapiitem` (`itemnum`) and Location→`mxapioperloc` (`location`). Maximo's WORKORDER is a *maintenance* order, not a production work order — it is deliberately unmapped. A site maps anything else in Maximo Settings; do not add defaults without checking the structure names.
- **Ambiguous matches refuse.** A key field that matches more than one record is an `AdapterError`, not a guess; a spec with no key fields resolves nothing.

## Hooks, entry points and endpoints

| Item | Detail |
| --- | --- |
| `foames_erp_adapters` | `foames.foames_adapters.maximo.adapter.MaximoAdapter` |
| `foames_mcp_tools` | `foames.foames_adapters.maximo.reads.mcp_tools` |
| Document method | `Maximo Settings.test_connection` |
| Whitelisted reads | `reads.ping`, `list_object_structures`, `list_objects`, `get_object`; they need read on Maximo Settings |

## Adding a reference type

Add a Maximo Entity Mapping row on Maximo Settings: the reference type, the object structure name, the comma-separated key fields tried in order, and the label fields. A new *kernel* reference type also needs the Select options on Maximo Entity Mapping extended, together with `REFERENCE_TYPES` and External Reference (see [../AGENTS.md](../AGENTS.md)).

## Tests

`test_client.py`, `test_entities.py` and `test_adapter.py` run without a site against `fake.py`; `doctype/maximo_settings/test_maximo_settings.py` is a site test (`IntegrationTestCase`) covering the settings validation, the registry entry and the connection. There is no IBM system in the tests.
