# AGENTS.md: the Odoo adapter

Read this when you work in `foames/foames_adapters/odoo/` or on the Odoo DocTypes under `foames/foames_adapters/doctype/`. The rules that hold for every adapter are in [../AGENTS.md](../AGENTS.md); the project-wide rules are in the root [AGENTS.md](../../../AGENTS.md). The human guide is [docs/vendors/odoo/](../../../docs/vendors/odoo/README.md).

## What it is

A remote adapter, registered under the key `ODOO` (`adapter.py`, class `OdooAdapter`). Odoo is an ERP whose **External JSON-2 API** (new in Odoo 19, the only external API left once XML-RPC/JSON-RPC are removed in Odoo 22) exposes every model's methods over `https://{host}/json/2/{model}/{method}` with a bearer API key. The adapter works with the Python standard library only — no `odoo-client-lib` or other vendor code:

- `POST /json/2/{model}/{method}` — `search_read`, `read` and `search` are used; `create`, `write` and `unlink` exist on the same surface but are **not implemented** (see below).
- `Authorization: bearer <api key>` and `X-Odoo-Database: <db>` headers on every call; the API key lives in a Password field of Odoo Settings.
- Access to the external API requires an Odoo plan that includes it (Custom on Enterprise pricing); Community exposes the same methods. Live connectivity is a deployment gate — see [docs/vendor-interoperability.md](../../../docs/vendor-interoperability.md).

**Read-only for now.** The tier analysis calls for writes through FoaMES's write gate; when a write path is added it must be an outbox posting per [../AGENTS.md](../AGENTS.md) rule 3 (idempotency, sequencing, `foames_write_gated_outboxes`, `outbox_may_send`), never a direct call.

## Rules specific to this adapter

- **No Odoo code, client library or instance metadata in the repository.** Model and field names in `entities.py` come from Odoo's documented models; every database's `/doc` page is the per-instance reference and a site corrects mappings in Odoo Settings.
- **Defaults are conservative.** `entities.py` maps only Item→`product.product` (lookup `default_code`), Location→internal `stock.location` (`complete_name`), Workstation→`mrp.workcenter`, Work Order→`mrp.production` (by `name`) and Job Card→`mrp.workorder` (by database `id`, since a work order's name is its operation name). Bill of Materials, Routing, Operation, Batch, Serial Number, Stock Movement, Unit of Measure and Asset have no default.
- **An External Reference id is the lookup field's value**, not necessarily the record id; `lookup_field: id` compares as an integer. The resolved `external_id` is the record id when the lookup is `id`, otherwise the given value.
- **Secrets:** the API key is a Password field of Odoo Settings, read with `get_password`; never logged.
- **Licensing:** Odoo Community is LGPL-3.0 and the adapter does not link or vendor Odoo code; the external API's plan availability is the customer's contract question, documented in the guide.

## Package map

Modules that import nothing from Frappe, tested without a site: `rest.py` (the JSON-2 client, read methods only, error classification), `entities.py` (reference-type → model specs, lookup domains, labels) and `fake.py` (a scripted stand-in for the JSON-2 API, including domain evaluation).

Frappe side: `adapter.py` (the registered class) and `reads.py` (whitelisted reads plus `mcp_tools`).

DocTypes in `foames/foames_adapters/doctype/`: `odoo_settings` (with the child table `odoo_model_mapping`). No outbox yet.

## Hooks, entry points and endpoints

| Item | Detail |
| --- | --- |
| `foames.foames_adapters.odoo.reads.mcp_tools` | Registered in `foames_mcp_tools`: `foames_odoo_get_product`, `foames_odoo_list_products`, `foames_odoo_list_manufacturing_orders`, `foames_odoo_get_workorder`. |
| `Odoo Settings.test_connection` | Document method (System Manager): reads one `res.users` row. |
| `foames.foames_adapters.odoo.reads.*` | Whitelisted reads: products, stock locations, work centers, manufacturing orders, work orders. `domain` arguments are JSON-encoded Odoo domains. Each checks read permission on Odoo Settings. |

## Adding a reference type

Map it in Odoo Settings (an Odoo Model Mapping row): model name, lookup field, label fields and an optional JSON domain. A new *kernel* reference type also needs the Select options on Odoo Model Mapping extended, together with `REFERENCE_TYPES` and External Reference (see [../AGENTS.md](../AGENTS.md)).

## Tests

The tests use `fake.py`, so no Odoo database is needed: `test_rest.py`, `test_entities.py` and `test_adapter.py` cover the pure modules and the registered class; `doctype/odoo_settings/test_odoo_settings.py` covers the DocType. They run under `bench --site <site> run-tests --app foames` because the adapters package imports Frappe.
