# AGENTS.md: the Acumatica adapter

Read this when you work in `foames/foames_adapters/acumatica/` or on the Acumatica DocTypes under `foames/foames_adapters/doctype/`. The rules that hold for every adapter are in [../AGENTS.md](../AGENTS.md); the project-wide rules are in the root [AGENTS.md](../../../AGENTS.md). The human guide is [docs/vendors/acumatica/](../../../docs/vendors/acumatica/README.md).

## What it is

A remote adapter, registered under the key `ACUMATICA` (`adapter.py`, class `AcumaticaAdapter`). Acumatica is an ERP with a manufacturing module; the adapter works over its contract-based REST API with the Python standard library only — no Acumatica code, SDK or API metadata:

- `https://{instance}/entity/{Endpoint}/{Version}/{Entity}` — contract entities, OData-style `$filter`/`$select`/`$expand`/`$top`/`$skip`. Endpoint and version live in Acumatica Settings (`Default`/`26.200.001` by default); a mapping row can override them per reference type.
- `https://{instance}/identity/connect/token` — OAuth 2.0 Resource Owner Password Credentials: `client_id`/`client_secret` of a registered client application plus the Acumatica user's name and password. Bearer token, refreshed from `expires_in` and once on a 401.
- The endpoint's `swagger.json` (OpenAPI 3.0) is the connectivity check and the field-name reference.

**Read-only for now.** The contract also accepts `PUT`/`PATCH` and entity actions (release, firm, confirmations), but no write path exists yet; adding one is a separate decision that must go through an outbox and the write gate per [../AGENTS.md](../AGENTS.md).

## Rules specific to this adapter

- **No Acumatica code or API metadata in the repository.** Entity and field names in `entities.py` come from Acumatica's public examples and release notes and are defaults to verify against the instance's `swagger.json`; a site corrects them in Acumatica Settings rather than us pasting instance metadata into the repo.
- **Defaults are conservative.** `entities.py` maps only Item→StockItem, Location→Warehouse, Workstation→WorkCenter, Work Order→ProductionOrder and Job Card→a production order's `Operations` expansion (`ORDER|OPERATION_NBR`). Bill of Materials, Routing, Operation, Batch, Serial Number, Stock Movement, Unit of Measure and Asset have no defensible default; sites map them deliberately.
- **An External Reference id is `|`-separated key values** in the order `key_fields` lists them; a composite mapping can end with a `child_key` picked from `child_expand` (the Job Card shape).
- **Secrets are Password fields** of Acumatica Settings (`client_secret`, `password`), read with `get_password`; the bearer token is held in memory only. Never log either.
- **On-premises only.** This adapter targets customer-hosted instances; Acumatica's cloud service is governed by its Subscription SaaS Agreement and sits on the roadmap as **Later**. Do not extend it to `*.acumatica.com` cloud tenants — see [docs/vendor-interoperability.md](../../../docs/vendor-interoperability.md).

## Package map

Modules that import nothing from Frappe, tested without a site: `rest.py` (token flow, contract-entity GETs, `unwrap` of Acumatica's `{"value": ...}` field wrapper, error classification), `entities.py` (reference-type → entity specs, id parsing, filters, labels, child picking) and `fake.py` (a scripted stand-in for the instance's HTTP surface).

Frappe side: `adapter.py` (the registered class) and `reads.py` (whitelisted reads plus `mcp_tools`).

DocTypes in `foames/foames_adapters/doctype/`: `acumatica_settings` (with the child table `acumatica_entity_mapping`). No outbox yet.

## Hooks, entry points and endpoints

| Item | Detail |
| --- | --- |
| `foames.foames_adapters.acumatica.reads.mcp_tools` | Registered in `foames_mcp_tools`: `foames_acumatica_get_stock_item`, `foames_acumatica_list_stock_items`, `foames_acumatica_list_production_orders`, `foames_acumatica_get_production_order_detail`. |
| `Acumatica Settings.test_connection` | Document method (System Manager): fetches a token and reads the endpoint's `swagger.json`. |
| `foames.foames_adapters.acumatica.reads.*` | Whitelisted reads: stock items, warehouses, work centers, production orders and order details, routing operations. Each checks read permission on Acumatica Settings. |

## Adding a reference type

Map it in Acumatica Settings (an Acumatica Entity Mapping row) from the endpoint's `swagger.json`: entity name, endpoint, key fields in id order, label fields, optional `$expand`, and — for a composite id — `child_expand`/`child_key`. A new *kernel* reference type also needs the Select options on Acumatica Entity Mapping extended, together with `REFERENCE_TYPES` and External Reference (see [../AGENTS.md](../AGENTS.md)).

## Tests

The tests use `fake.py`, so no instance is needed: `test_rest.py`, `test_entities.py` and `test_adapter.py` cover the pure modules and the registered class; `doctype/acumatica_settings/test_acumatica_settings.py` covers the DocType. They run under `bench --site <site> run-tests --app foames` because the adapters package imports Frappe.
