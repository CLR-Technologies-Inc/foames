# Fiix by Rockwell Automation

The Fiix adapter connects FoaMES to a Fiix CMMS tenant. Fiix's API is not RESTful: every call is a
signed POST to `https://{tenant}.macmms.com/api/` whose body names a request class
(`FindRequest`, `FindByIdRequest`) and whose `Authorization` header is an HMAC-SHA256 of the
request URL keyed with the API secret. The adapter is **read-only** — it resolves references and
serves finds; Fiix's Add/Change/Remove requests are not exposed, so there is no outbox and
nothing for read-only mode to gate.

| Direction | What | How |
| --- | --- | --- |
| FoaMES reads Fiix | Resolve External References: assets, locations, and whatever object class a site maps | `FindByIdRequest` by numeric id, or `FindRequest` by exact `strCode`/`strName` |
| Users and agents read Fiix | Ping, object lists and lookups | The whitelisted methods in `reads.py` and the `foames_fiix_*` MCP tools |
| Maintenance data flows back | Not through this adapter | A Fiix work order is a maintenance order; postings would be a separate write-gated proposal |

The client is written from Fiix's public API guide and the Apache-2.0 `fiix-cmms-api` and
`fiix-cmms-client-js` sources, using the Python standard library only. No Fiix SDK or API
metadata is included in this repository.

## What the adapter knows, and what you tell it

Fiix objects are addressed by class name (`Asset`, `WorkOrder`, `User`, `MeterReading`,
`PurchaseOrder`, `Stock`, ...) and numeric `id`. Fiix has **no separate Location object**:
sites, facilities, locations and equipment are all `Asset` records in one hierarchy —
`intKind` tells them apart and `intAssetLocationID`/`intAssetParentID` link them.

The defaults are the correspondences that are defensible without knowing the tenant:

| Reference Type | Fiix class |
| --- | --- |
| Asset | `Asset` |
| Location | `Asset` (the asset node that is the location) |

Everything else is unmapped until you add an **Entity Mapping** row: the reference type, the Fiix
class name (from Fiix's API reference) and the label field. A Fiix work order is a *maintenance*
order, not a production work order, so Work Order is deliberately left for a site to map
consciously. An External Reference's External ID is the object's numeric `id`; a non-numeric ID
is matched exactly against `strCode` and then `strName`, and more than one match is an error,
never a guess.

## Setup checklist

| Step | Where | Done when |
| --- | --- | --- |
| 1. Register an API application and note its keys | Fiix: Settings > Connect Management > Fiix API Application Settings | You have the App Key (`macmmsackp...`), Access Key (`macmmsaakp...`) and Secret Key (shown once) |
| 2. Fill in **Fiix Settings**: Base URL, App Key, Access Key, Secret Key | FoaMES | The form saves |
| 3. Press **Test Connection** | FoaMES | "Connected to ..." is shown (reads one Asset row — proves address, TLS, keys and signature) |
| 4. Add **Entity Mappings** for reference types the defaults do not cover | FoaMES | An External Reference of each type resolves |
| 5. Tick **Enabled**; set **Default ERP System** to `FIIX` in FoaMES Settings only if Fiix is where new references should point | FoaMES | New references resolve against Fiix |

The base URL must be `https://`; plain HTTP would carry the API keys unencrypted. The API keys
inherit the permissions of the Fiix user that registered the application — use an account scoped
for read-only access. The API is part of Fiix's Enterprise plan with a per-user daily call
allowance; size discovery and sync jobs accordingly. If the tenant certificate comes from a
private CA, put the PEM file's path on the server in **CA Bundle Path**.

## Reading Fiix

The whitelisted methods (desk, API and the MCP tools `foames_fiix_*`) need read permission on
Fiix Settings:

- `ping()` — one Asset row; proves tenant, keys and signature.
- `list_objects(object, fields, filters, order_by, start_index, max_objects)` — one page of Fiix
  objects. `object` is a friendly name (`asset`, `work_order`, `user`, `meter_reading`,
  `purchase_order`, `stock`, ...) or any published Fiix class name; `filters` is a list of
  `{"ql": "field = ?", "parameters": [...]}` in Fiix's own filter shape.
- `get_object(object, object_id)` — one object by numeric id.

## Licensing and terms

The adapter is Apache-2.0 and written from Fiix's public documentation and Apache-2.0 SDK
sources; FoaMES contains none of their code. Using the Fiix API requires a Fiix tenant on the
Enterprise plan — each site brings its own, and the API keys inherit that account's
permissions. Fiix is governed by the Rockwell Software and Cloud Services Agreement; the
Rockwell clause on third-party programmatic interfaces (§1.4.10 of the Software and Cloud
Services Agreement) is worth a site's own confirmation. See
[../../vendor-interoperability.md](../../vendor-interoperability.md) for the record of what was
read and what remains unverified; live connectivity against a real tenant is a deployment gate
recorded there, not a claim made by this adapter.
