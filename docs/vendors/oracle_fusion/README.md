# Oracle Fusion Cloud SCM

The Oracle Fusion adapter connects FoaMES to an Oracle Fusion Cloud SCM pod over its
SCM REST resources (`/fscmRestApi/resources/{version}/{resource}`). Out of the box it
resolves items, discrete work orders and work order operations (a Job Card in FoaMES
terms), and the whitelisted reads and MCP tools serve the same records to users and
agents. **The adapter only reads** — Fusion's REST API accepts writes, but no write
path ships here; anything that posts to Fusion is a separate, gated decision.

| Direction | What | How |
| --- | --- | --- |
| FoaMES reads Fusion | Resolve External References: items, work orders, work order operations | The resource's `q` finder (`Field="value"` clauses joined with `and`) |
| Users and agents read Fusion | Items, work orders and their operations | The whitelisted methods in `reads.py` and the `foames_fusion_*` MCP tools |
| FoaMES writes Fusion | Nothing yet | Fusion's REST API accepts writes; a write path would go through the write gate and an outbox like every other connector |

The adapter is written from Oracle's public documentation and uses the Python standard
library only. No Oracle SDK or API metadata is included in this repository. Oracle's
`node-red-nodes` samples are UPL-licensed; they informed the design but no code is
copied. See [../../vendor-interoperability.md](../../vendor-interoperability.md) for
the record of what was read and what remains unverified; live connectivity against a
real pod is a deployment gate recorded there, not a claim made by this adapter.

## What the adapter knows, and what you tell it

The client speaks to `https://{pod}/fscmRestApi/resources/{version}/{resource}` with
`onlyData=true`, asking for `fields`, `q`, `expand`, `limit` and `offset`. Collections
walk the pages until `hasMore` goes false or the caller's limit is reached.

Sign-in is one of two methods on **Oracle Fusion Settings**:

- **OAuth 2.0** — client credentials against the pod's IDCS token endpoint
  (`https://idcs-….identity.oraclecloud.com/oauth2/v1/token`), with an optional scope.
  The token is cached in memory until just before it expires.
- **HTTP Basic** — an integration user's name and password, for pods whose security
  policy allows it.

Which Fusion resource each FoaMES reference type resolves to is yours to say. The
defaults are the correspondences that are defensible without knowing your pod:

| Reference Type | Resource | Key fields (`external_id` parts, `\|`-separated) |
| --- | --- | --- |
| Item | `itemsV2` | `OrganizationCode` \| `ItemNumber` |
| Work Order | `workOrders` | `OrganizationCode` \| `WorkOrderNumber` |
| Job Card | `WorkOrderOperation`, as the child collection `workOrders/{WorkOrderId}/child/WorkOrderOperation` | `OrganizationCode` \| `WorkOrderNumber` \| `OperationSequenceNumber` |

Fusion keeps one item row per inventory organization and scopes work orders per
organization too, so the External IDs are `ORGANIZATION_CODE|ITEM_NUMBER` (for
example `M1|MTS-100`) and `ORGANIZATION_CODE|WORK_ORDER_NUMBER` (for example
`M1|WO-100`). A Job Card resolves through its parent work order: the leading id
parts find the `workOrders` row, its `WorkOrderId` goes into the child path, and
the last part keys the operation. If your pod's field spellings differ, an
**Entity Mapping** row overrides the resource, the key fields, the parent fields
and an optional `extra_q` restriction such as `OrganizationCode="M1"`.

Everything else is unmapped until you add an **Entity Mapping** row: the reference
type, the resource name, the comma-separated key fields in `external_id` order,
optional label fields, an optional `q` restriction the pod needs (a ledger,
organization or status filter), and — for a record Fusion exposes only as a child
collection — the Parent Entity, Parent Key Fields and Parent Id Field that build
the `{parent}/{id}/child/{resource}` path. Field spellings differ between pods and
releases — check the pod's resource metadata before writing a row.

## Setup checklist

| Step | Where | Done when |
| --- | --- | --- |
| 1. A Fusion integration user or OAuth client application with read access to the SCM REST resources, and the pod's REST base URL | Oracle Cloud console / IDCS | You can sign in and `…/fscmRestApi/resources/11.13.18.05/itemsV2?q=ItemNumber="…"&onlyData=true` answers |
| 2. Fill in **Oracle Fusion Settings**: Instance URL, REST Resource Version, Authentication, Token URL (OAuth) or User Name/Password (Basic), Client ID/Secret if OAuth | FoaMES | The form saves |
| 3. Press **Test Connection** | FoaMES | "Connected to ..." is shown (fetches a token where needed, reads one item) |
| 4. Add **Entity Mappings** for reference types the defaults do not cover | FoaMES | An External Reference of each type resolves |
| 5. Tick **Enabled**; set **Default ERP System** to `ORACLE_FUSION` in FoaMES Settings only if Fusion is where new references should point | FoaMES | New references resolve against Fusion |

If the pod's certificate chains to a private CA, put the PEM file's path on the server
in **CA Bundle Path**. The Instance URL must be `https://`; plain HTTP would carry the
credentials unencrypted.

## Reading Fusion

The whitelisted methods (desk, API and the MCP tools `foames_fusion_*`) need read
permission on Oracle Fusion Settings:

- `get_item(item_number, organization_code)` — one item by Item Number on the
  mapped Item resource; pass the organization code when the number is not unique
  across organizations.
- `list_items(query, fields, limit)` — items matching an optional `q` finder, for
  example `Status="Active"`.
- `get_work_order(work_order_number, organization_code)` /
  `list_work_orders(query, fields, limit)` — discrete work orders.
- `list_work_order_operations(work_order_number, organization_code, limit)` /
  `get_work_order_operation(work_order_number, operation_sequence_number,
  organization_code)` — the operations of one work order (Job Cards), read through
  the work order's child collection.

`query` is a `q` finder expression; `fields` is a comma-separated field list;
`limit` is clamped to the adapter's maximum.

## Licensing and terms

The adapter is Apache-2.0 and written from Oracle's public documentation. Using the
Fusion REST API requires a licensed Fusion Cloud SCM pod — each site brings its own,
with its own integration user or OAuth client application. Oracle's website terms
bar automated reading of oracle.com and docs.oracle.com, so a person reads the Oracle
Cloud agreements; nothing in this repository was fetched that way. See
[../../vendor-interoperability.md](../../vendor-interoperability.md) for the record.
