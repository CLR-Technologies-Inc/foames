# AGENTS.md: the Fiix adapter

Read this when you work in `foames/foames_adapters/fiix/` or on the Fiix DocTypes under `foames/foames_adapters/doctype/`. The rules that hold for every adapter are in [../AGENTS.md](../AGENTS.md), the project-wide rules are in the root [AGENTS.md](../../../AGENTS.md), and the human guide is [docs/vendors/fiix/](../../../docs/vendors/fiix/README.md).

## What it is

A remote, **read-only** adapter, registered under the key `FIIX` (`adapter.py`, class `FiixAdapter`). Fiix is Rockwell Automation's cloud CMMS. Its API is not RESTful: every call is a POST to `https://{tenant}.macmms.com/api/` whose URL carries `service`, `action` (the request class, for example `FindRequest`), `accessKey`, `appKey`, `timestamp` and the signature parameters, and whose `Authorization` header is the HMAC-SHA256 of the URL minus its scheme, keyed with the API secret key. Fiix answers API errors with HTTP 200 and an `error` object in the body.

The site configures one **Fiix Settings** single DocType: the tenant base URL, the three API keys (the secret is a Password field) and entity mappings. The Fiix read methods in `reads.py` (also on the MCP server) expose the same API to users and agents.

## Package map

Modules that import nothing from Frappe, tested without a site: `client.py` (the signed-request client: URL building, HMAC signature, request envelope, error classification), `entities.py` (which Fiix class each kernel reference type resolves to, plus label/id extraction), `fake.py` (a scripted stand-in for a Fiix tenant) and the `test_*.py` files.

Frappe side: `adapter.py` (the registered class) and `reads.py` (whitelisted reads and `mcp_tools`).

DocTypes in `foames/foames_adapters/doctype/`: `fiix_settings` (with the child table `fiix_entity_mapping`). There is no outbox DocType: the adapter never writes.

## Rules specific to this adapter

- **Written from Fiix's public documentation and Apache-2.0 SDK sources only.** `client.py` follows the published no-SDK guide and the `fiix-cmms-api`/`fiix-cmms-client-js` repositories on GitHub. Do not copy SDK code into the repository; the client is an independent implementation. Verify against a real tenant at deployment; that check is a release gate, not a blocker for synthetic development.
- **Read-only by design.** The API has Add/Change/Remove requests; this adapter exposes only `FindRequest` and `FindByIdRequest`. Do not add a write path without the write gate and an outbox.
- **Fiix answers errors inside a 200.** Always check the body's `error` object — `client.py` does this in `post`. A missing object is `object: null`, not an error.
- **Credentials** are the API application's App Key, Access Key and Secret Key, from Fiix Settings > Connect Management > Fiix API Application Settings. The secret is a Password field read with `get_password`; never logged. The API key inherits its registering user's permissions — document that a read-scoped Fiix user is the right account.
- **No guessed class defaults beyond the defensible two.** `DEFAULT_ENTITIES` maps Asset to `Asset` and Location to `Asset` (Fiix locations are Asset records in one hierarchy; `intKind` distinguishes site/facility/location/equipment). A Fiix work order is a *maintenance* order, not a production work order, so Work Order and everything else is deliberately unmapped — a site maps it in Fiix Settings. External ids are numeric Fiix `id`s, or an exact `strCode`/`strName`; an ambiguous name match is an error, never a guess.

## Hooks, entry points and endpoints

| Item | Detail |
| --- | --- |
| `foames_erp_adapters` | `foames.foames_adapters.fiix.adapter.FiixAdapter` |
| `foames_mcp_tools` | `foames.foames_adapters.fiix.reads.mcp_tools` |
| Document method | `Fiix Settings.test_connection` |
| Whitelisted reads | `reads.ping`, `list_objects`, `get_object`; they need read on Fiix Settings |

## Adding a reference type

Add a Fiix Entity Mapping row on Fiix Settings: the reference type, the Fiix class name (from the published API object reference) and the label field. A new *kernel* reference type also needs the Select options on Fiix Entity Mapping extended, together with `REFERENCE_TYPES` and External Reference (see [../AGENTS.md](../AGENTS.md)).

## Tests

`test_client.py`, `test_entities.py` and `test_adapter.py` run without a site against `fake.py`; `doctype/fiix_settings/test_fiix_settings.py` is a site test (`IntegrationTestCase`) covering the settings validation, the registry entry and the connection. There is no Fiix tenant in the tests.
