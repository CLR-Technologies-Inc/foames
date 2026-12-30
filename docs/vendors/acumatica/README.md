# Acumatica

Acumatica is an ERP with a manufacturing module. FoaMES reaches a customer-hosted instance over its **contract-based REST API** with the Python standard library — no Acumatica code, SDK or instance metadata is in the repository. The adapter is **read-only**: it resolves External References and exposes read methods; the contract's writes and actions are a separate, gated decision that is not implemented yet.

| Adapter key | Code | What it does |
| --- | --- | --- |
| `ACUMATICA` | `foames/foames_adapters/acumatica/` | Reference resolution + whitelisted reads + MCP tools |

## What it talks to

- **Contract entities:** `https://{instance}/entity/{Endpoint}/{Version}/{Entity}` — for example `.../entity/Default/26.200.001/StockItem` or `.../entity/MANUFACTURING/26.200.001/ProductionOrderDetail`. Queries use OData `$filter`, `$select`, `$expand`, `$top`, `$skip`; entity fields come back wrapped as `{"value": ...}` and are unwrapped for you.
- **OAuth 2.0:** `https://{instance}/identity/connect/token`, Resource Owner Password Credentials — `grant_type=password` with a registered client application's `client_id`/`client_secret` and the Acumatica user's name and password. The bearer token is cached for `expires_in` and refreshed once on a 401.
- **OpenAPI schema:** `{endpoint}/{version}/swagger.json` lists every entity and field the endpoint exposes — the field-name reference for entity mappings, and what **Test Connection** reads.

Endpoint and version are per contract release (Web Service Endpoints, SM207060); the defaults are `Default` / `26.200.001` and a mapping row can override either per reference type.

## Reference resolution

An External Reference's `external_id` is the entity's key value(s), `|`-separated in the order the mapping's **Key Fields** lists them. Defaults:

| Kernel type | Entity (endpoint) | Id | Label |
| --- | --- | --- | --- |
| Item | `StockItem` (Default) | `InventoryID` | `InventoryCD`, `Description` |
| Location | `Warehouse` (Default) | `WarehouseID` | `Description`, `WarehouseID` |
| Workstation | `WorkCenter` (MANUFACTURING) | `WorkCenterID` | `Description`, `WorkCenterID` |
| Work Order | `ProductionOrder` (MANUFACTURING) | `ProductionNbr` | `ProductionNbr`, `InventoryID` |
| Job Card | `ProductionOrderDetail` (MANUFACTURING) | `ORDER\|OPERATION_NBR` | order + operation |

A **Job Card** resolves one operation of a production order: `AM000037|0010` reads the order detail with `$expand=Operations` and picks the operation whose `OperationNbr` matches. Field names were taken from Acumatica's public examples and release notes — verify them against your instance's `swagger.json` and correct any mapping row in **Acumatica Settings → Entity Mappings**. Bill of Materials, Routing, Operation, Batch, Serial Number, Stock Movement, Unit of Measure and Asset have no default; map them when you know the entity.

## Setup

1. In Acumatica, register a client application for the Resource Owner Password Credentials flow (its `client_id` has the form `GUID@Tenant`) and create a user whose roles can read the entities you map. Note the contract endpoint versions on **Web Service Endpoints** (SM207060).
2. In FoaMES, open **Acumatica Settings**: enable it, set the **Instance URL** (including the instance name when it is not installed at the site root, e.g. `https://host/AcumaticaDB`), the **Contract Endpoint** and **Contract Version**, the **Company** when the instance hosts tenants, and the OAuth fields — client ID, client secret and the user's name and password (Password fields).
3. Check the **Entity Mappings** rows against `swagger.json`; adjust field names or add rows for the reference types you use.
4. **Test Connection** fetches a token and reads the endpoint's OpenAPI schema.

## Reads and MCP tools

Whitelisted reads (each checks read permission on Acumatica Settings): `get_stock_item`, `list_stock_items`, `get_warehouse`, `get_work_center`, `list_production_orders`, `get_production_order`, `get_production_order_detail`, `get_operation`. `filter` arguments are OData expressions against the entity's fields.

MCP tools: `foames_acumatica_get_stock_item`, `foames_acumatica_list_stock_items`, `foames_acumatica_list_production_orders`, `foames_acumatica_get_production_order_detail`.

## Licensing note

The adapter is written from Acumatica's public documentation and contract behaviour — no Acumatica code or instance metadata. Acumatica publishes OpenAPI endpoint definitions under MIT in its `AcumaticaRESTAPIClientForCSharp` repository; nothing from that repository is vendored here. The **Subscription SaaS Agreement** restricts what a *cloud* customer may do with the service and documentation, so this adapter targets customer-hosted instances; Acumatica's cloud service is on the roadmap as **Later** — see [../../vendor-interoperability.md](../../vendor-interoperability.md).
