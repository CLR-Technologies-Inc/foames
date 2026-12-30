# Odoo

Odoo is an ERP (Community LGPL-3.0, Enterprise under subscription). FoaMES reaches a database over its **External JSON-2 API** (new in Odoo 19; the only external API once XML-RPC and JSON-RPC are removed in Odoo 22) with the Python standard library — no `odoo-client-lib` or other vendor code, and no Odoo documentation text (CC BY-SA) copied into the repository. The adapter is **read-only** for now: it resolves External References and exposes read methods; writes are the planned next step through FoaMES's write gate.

| Adapter key | Code | What it does |
| --- | --- | --- |
| `ODOO` | `foames/foames_adapters/odoo/` | Reference resolution + whitelisted reads + MCP tools |

## What it talks to

- **JSON-2 API:** `POST https://{host}/json/2/{model}/{method}` — `search_read`, `read` and `search` are used. Headers: `Authorization: bearer <api key>`, `X-Odoo-Database: <db>`, JSON body with the method's parameters (`domain`, `fields`, `offset`, `limit`, `order`, `ids`).
- **API key:** created by the integration user under *Preferences → Account Security → New API Key*. Odoo 19 caps key lifetimes (about three months); rotate on expiry.
- **Plan availability:** the external API is a paid-plan feature on Enterprise (Custom plan per current pricing); Odoo Community exposes the same methods. An integration user may count as a licensed user — the site's contract question.

## Reference resolution

An External Reference's `external_id` is the value of the mapped model's **lookup field** — found through `search_read`, not assumed to be the record id. Defaults:

| Kernel type | Model | Lookup field | Label |
| --- | --- | --- | --- |
| Item | `product.product` | `default_code` (Internal Reference) | `display_name` |
| Location | `stock.location` | `complete_name`, restricted to `usage = internal` | `display_name` |
| Workstation | `mrp.workcenter` | `name` | `display_name` |
| Work Order | `mrp.production` | `name` | `display_name` |
| Job Card | `mrp.workorder` | `id` (a work order's `name` is its operation name, shared across manufacturing orders) | `display_name` |

Check model and field names against the database's `/doc` page and correct any row in **Odoo Settings → Model Mappings** (model, lookup field, label fields, optional JSON domain). Bill of Materials, Routing, Operation, Batch, Serial Number, Stock Movement, Unit of Measure and Asset have no default.

## Setup

1. In Odoo, create an integration user (or use a dedicated one) with read access to the models you map, and generate an API key for it.
2. In FoaMES, open **Odoo Settings**: enable it, set the **Instance URL**, **Database** name and **API Key**.
3. Check the **Model Mappings** rows against `/doc`; adjust lookup fields or add rows.
4. **Test Connection** reads one `res.users` row — proves address, TLS, database name and key.

## Reads and MCP tools

Whitelisted reads (each checks read permission on Odoo Settings): `get_product`, `list_products`, `get_stock_location`, `get_workcenter`, `list_manufacturing_orders`, `get_manufacturing_order`, `get_workorder`. `domain` arguments are JSON-encoded Odoo domains.

MCP tools: `foames_odoo_get_product`, `foames_odoo_list_products`, `foames_odoo_list_manufacturing_orders`, `foames_odoo_get_workorder`.

## Licensing note

The adapter is an independent client written from Odoo's public API documentation — Odoo Community (LGPL) and Enterprise code stay out, and the CC BY-SA documentation text is not reproduced. `odoo-client-lib` (BSD-3-Clause) exists but is not a dependency; the client is ~200 lines of standard library. Whether an integration user needs a paid seat, and rate limits under the Cloud acceptable-use policy, are the site's contract questions — see [../../vendor-interoperability.md](../../vendor-interoperability.md).
