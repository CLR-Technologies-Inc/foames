# IBM Maximo Manage

Adapter key `MAXIMO`, class `MaximoAdapter`, registered through `foames_erp_adapters`. Code:
`foames/foames_adapters/maximo/`; setup DocType: **Maximo Settings** (`Maximo Entity Mapping`
child table). Guide to the adapter layer: [docs/adapters.md](../../adapters.md).

## What it connects to

IBM Maximo Manage — IBM's enterprise asset-management system, including Maximo Application
Suite deployments — through its REST/JSON API, which is built on OSLC. Collections of
*object structures* (for example `mxapiasset`, `mxapiitem`, `mxapiwodetail`) live under
`{base}/oslc/os/{structure}` and are filtered with `oslc.where`, narrowed with
`oslc.select`, sorted with `oslc.orderBy` and paged with `oslc.pageSize`/`pageno`. Answers
box records under `member` with page navigation under `responseInfo`.

**Read-only.** The adapter resolves External References and the whitelisted reads are GETs;
Maximo's POST/PUT/DELETE are deliberately not exposed.

## Authentication

Two stateless schemes, chosen on Maximo Settings:

- **API Key** — the integration user's API key (Maximo's *API Keys* application) sent as the
  `apikey` header. This is the mode Maximo Manage supports.
- **MAXAUTH** — `user:password` base64-encoded in the `maxauth` header, for older Manage
  deployments.

BASIC and FORM logins exist on some deployments but need session cookies; they are
unsupported — use an API key or MAXAUTH. The secret material lives in Password fields on
Maximo Settings, read with `get_password`.

## Setup

1. **Maximo Settings** → Enabled, Base URL `https://{host}/maximo` (the context root,
   including `/maximo`), Auth Method, credentials. Optional CA Bundle Path for a private CA.
2. **Test Connection** reads one `mxapiasset` row — it proves address, TLS, credentials and
   that the user can read the Asset object structure.
3. Entity mappings: the defaults map Asset→`mxapiasset` (key `assetnum`),
   Item→`mxapiitem` (`itemnum`) and Location→`mxapioperloc` (`location`). Maximo's
   WORKORDER is a *maintenance* order, not a production work order, so Work Order is
   unmapped by default — add a row for it (structure `mxapiwodetail`, key `wonum`) or any
   other structure deliberately. A mapping row names the object structure, the comma-separated
   key fields tried in order for External ID lookups, and the label fields.
4. External References store the business key (`assetnum`, `itemnum`, `location`, ...) —
   matched with `oslc.where` equality; an ID containing a double quote is refused. A key matching more
   than one record is an error, not a guess.

## Reads

Whitelisted methods (need read on Maximo Settings) and the matching `foames_maximo_*` MCP
tools:

| Method | MCP tool | Does |
| --- | --- | --- |
| `ping` | `foames_maximo_ping` | One Asset row; proves the connection |
| `list_object_structures` | `foames_maximo_list_object_structures` | The OSLC-exposed structure names |
| `list_objects` | `foames_maximo_list_objects` | One page of a structure, with `where`/`select`/`order_by`/`page_size`/`page` |
| `get_object` | `foames_maximo_get_object` | First record matching a `where` clause |

`object_name` accepts the friendly names in `reads.py` (asset, item, location, person,
work_order, work_order_header, service_request, purchase_order, inventory_balance,
inventory, meter) or any API-enabled structure name.

## Licensing and terms

FoaMES ships an independent, read-only client written from IBM's public Maximo Manage
documentation; no IBM code is included. Using it against a server needs the site's own
Maximo licence and an integration user whose security group can read the object
structures. Object-structure-level authorization may have to be granted per structure —
see IBM's docs on object structure security. Live connectivity against a real server is
**unverified** — a deployment gate.
