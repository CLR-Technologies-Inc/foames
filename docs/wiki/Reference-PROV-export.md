FoaMES exports the history of any write held by [read-only mode](https://github.com/CLR-Technologies-Inc/foames/blob/main/docs/read-only-mode.md) as a [W3C PROV](https://www.w3.org/TR/prov-overview/) document: who asked for the write, through which connector, who signed it with what meaning and reason, and what ran. Any PROV tool (ProvToolbox, the Python `prov` package, a triple store after conversion) can read the chain. For readers of the Write Audit Log, every activity names the audit entry and hash it was read from; other readers get the chain as the Pending Write records it, without failed signature attempts or audit hashes (`foames:auditIncluded` is `false`).

The export is a view of two records that stay the authority: the **Pending Write** and the hash-chained **Write Audit Log**. It reads them and changes nothing.

## Getting it

| Where | How |
| --- | --- |
| Desk | A Pending Write's **Provenance** menu: **PROV-JSON** or **PROV-N** downloads the file |
| HTTP | `GET /api/method/foames.foames_kernel.write_provenance.get_write_provenance?pending_write=PW-0000007&fmt=prov-json` |
| MCP | `foames_get_write_provenance(pending_write, fmt)` |
| Python | `foames.foames_kernel.provenance.write_provenance(pending, audit_entries, site_url=...)` builds the document from plain dicts, with no site |

`fmt` is `prov-json` (default; the [PROV-JSON](https://www.w3.org/submissions/prov-json/) object) or `prov-n` ([PROV-N](https://www.w3.org/TR/prov-n/) text).

## Permissions

The export follows the permissions of the records it reads, so a chain never shows a reader more than those records do.

| Rule | Effect |
| --- | --- |
| Read on the Pending Write | Required. A missing Pending Write and one the reader may not read give the same error |
| Read on the write's machine | Required when the write names a machine; otherwise the write is treated as not found. A machine deleted since the write stays readable for a reader with read on Machine and no User Permission on Machine |
| Read on Write Audit Log | The audit entries, failed signature attempts and per-entry hashes are included. Without it, the chain is built from what the Pending Write itself records |
| Read on the record the write concerns (an outbox posting) | The record appears as an entity. Without it, the record is left out |
| A linked record, or an audit entry about a machine the reader may not read | Left out and counted in `foames:withheld` on the Pending Write entity. A reader without read on Write Audit Log sees `foames:auditIncluded` `false` instead, and no count of entries they may not read |

Payloads and results appear only as SHA-256 hashes. Their content stays on the Pending Write.

## Identifiers

Two prefixes are declared in every document.

| Prefix | Expands to | Used for |
| --- | --- | --- |
| `site` | `<site URL>/app/` | Records on the site: `site:pending-write/PW-0000007`, `site:user/<user>`, `site:machine/<machine>`, `site:write-audit-log/WAL-…`, `site:connector-write-policy/<connector>`. Each expands to the record's desk URL. Parts of a Pending Write are fragments: `#request`, `#sign-off`, `#signature`, `#release`, `#execution`, `#result`, `#withdrawal`, `#attempt` (and `#attempt-2` and so on for repeats) |
| `foames` | `https://github.com/CLR-Technologies-Inc/foames/wiki/Reference-PROV-export#` | The vocabulary on this page |

Local names are percent-encoded where PROV-N needs it (a space is `%20`). Times are `xsd:dateTime` with the site's time zone offset.

## The mapping

| FoaMES | PROV | Relations |
| --- | --- | --- |
| Pending Write | entity, `foames:PendingWrite` | `wasGeneratedBy` the request; `wasAttributedTo` the requester; `wasDerivedFrom` its outbox posting when it holds one |
| Request (Held for Sign-off) | activity, `foames:WriteRequest` (also `foames:AgentToolCall` for an MCP tool call) | `wasAssociatedWith` the requester (`prov:role` `foames:requester`) and the connector (`foames:connector`) |
| Failed signature | activity, `foames:SignatureAttempt` | `used` the Pending Write; `wasAssociatedWith` the user who tried |
| Sign-off (Signed or Rejected) | activity, `foames:SignOff` | `used` the Pending Write; `wasAssociatedWith` the signer; `wasInformedBy` the request |
| Electronic signature | entity, `foames:ElectronicSignature` | `wasGeneratedBy` the sign-off; `wasDerivedFrom` the Pending Write; `wasAttributedTo` the signer |
| Rejection | | the Pending Write `wasInvalidatedBy` the sign-off |
| Release to send (outbox) | activity, `foames:Release` | `used` the Pending Write and the posting; `wasAssociatedWith` the connector with the signature as `prov:plan`; `wasInformedBy` the sign-off |
| Execution (tool call or registered action) | activity, `foames:Execution` | `used` the Pending Write; `wasAssociatedWith` the write gate with the signature as `prov:plan`; on success, the write gate `actedOnBehalfOf` the requester, since it ran the write as them; `wasInformedBy` the sign-off |
| Result | entity, `foames:WriteResult` | `wasGeneratedBy` the execution; `wasDerivedFrom` the Pending Write |
| Withdrawal | activity, `foames:Withdrawal` | the Pending Write `wasInvalidatedBy` it |
| User | agent, `prov:Person` | `prov:label` is the full name |
| Connector | agent, `prov:SoftwareAgent`, `foames:Connector` | |
| Write gate | agent `foames:write-gate`, `prov:SoftwareAgent`, `foames:WriteGate` | |

Activities are instantaneous: start and end are the time of their audit entry.

## Vocabulary

Types: `foames:PendingWrite`, `foames:ElectronicSignature`, `foames:WriteResult`, `foames:OutboxPosting`, `foames:Record`, `foames:WriteRequest`, `foames:AgentToolCall`, `foames:SignatureAttempt`, `foames:SignOff`, `foames:Release`, `foames:Execution`, `foames:Withdrawal`, `foames:Connector`, `foames:WriteGate`.

Roles: `foames:requester`, `foames:connector`, `foames:signer`, `foames:signedPayload`, `foames:subject`, `foames:executor`.

| Attribute | On | Value |
| --- | --- | --- |
| `foames:connector`, `foames:kind`, `foames:action`, `foames:status`, `foames:requestSource`, `foames:sequenceGroup` | Pending Write | As stored on the Pending Write |
| `foames:payloadHash` | Pending Write | SHA-256 of the exact payload, as sealed at the request |
| `foames:workOrder`, `foames:jobCard`, `foames:processRun` | Pending Write | The context the write is logged against |
| `foames:machine` | Pending Write | The machine, as a `site:machine/…` name |
| `foames:auditIncluded` | Pending Write | `true` when the audit entries were read |
| `foames:withheld` | Pending Write | How many linked records or entries were left out for the reader |
| `foames:meaning`, `foames:reason`, `foames:signedAt`, `foames:signatureHash` | Electronic signature | The signature's meaning (Approved or Rejected), reason, time and seal |
| `foames:resultHash` | Result | SHA-256 of the stored result |
| `foames:auditEvent`, `foames:auditEntry`, `foames:entryHash`, `foames:previousHash` | Activities | The audit event, its entry, and the entry's chain hashes |
| `foames:reason`, `foames:error` | Activities | The reason logged with the step; the error of a failed execution |

## Checking an export

Each `foames:entryHash` is the hash the Write Audit Log stores for that entry, and `foames:previousHash` links it to the entry before it. **Verify Chain** on the Write Audit Log (or `write_gate.verify_audit_trail()`) recomputes the chain, and **Verify Seal** on the Pending Write recomputes its payload and signature hashes, so an export can be checked against both.

## Related standards

`foames:AgentToolCall` corresponds to the AgentTool activity of PROV-AGENT (Souza et al., *PROV-AGENT: Unified Provenance for Tracking AI Agent Interactions in Agentic Workflows*, arXiv:2508.02866), which extends PROV for agent tool calls made over the Model Context Protocol. The process event log exports (XES and OCEL 2.0) are described in [Mine your process](How-to-Mine-your-process).
