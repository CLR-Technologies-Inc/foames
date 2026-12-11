# Open platform, paid scale

FoaMES starts as an open platform that a plant can deploy in an afternoon and connect to its machines, its ERP and its AI agents within days. As a plant grows into high volumes and regulated work, the paid platform adds the capacity, record-keeping and controls that auditors, customers and regulators expect. Every edition keeps the same data model, the same APIs and the same integrations, so a plant moves up without rebuilding what it already connected.

## Why an open, easy-to-deploy platform

Integration is where most MES projects spend their time and budget. FoaMES puts quick integration first:

- **One app on a widely used framework.** FoaMES is a [Frappe](https://frappe.io/framework) app. It installs on a standard bench, runs beside ERPNext on the same site, or reaches SAP S/4HANA and other systems through an adapter. A development bench creates a working site with `./bench.sh up` from `docker/`, and `./bench.sh serve` opens it on port 8000 ([Tutorial 1](Tutorial-1-Install-FoaMES)).
- **Open protocols at the edge.** Machines report over a signed webhook, MQTT, OPC UA or Sparkplug B, so most lines connect with equipment and gateways they already own ([Send machine data](How-to-Send-machine-data)).
- **Source you can read and change.** Integrators and plant engineers see exactly how each adapter maps data, and they extend it for their own systems. The [Apache-2.0 licence](Explanation-Why-Apache-2.0) lets them do that inside their own products.
- **Low-risk first steps.** [Read-only mode](https://github.com/CLR-Technologies-Inc/foames/blob/main/docs/read-only-mode.md) lets a pilot read from connected systems first. Each write FoaMES makes to another system waits for a person's e-signature, or is refused and logged when the connector is set to Block. A plant proves the value on one line before it commits more.
- **Agents connect the same way people do.** The MCP server gives any AI agent the floor under normal user permissions, so new analyses reach the floor without new integration work ([Tutorial 3](Tutorial-3-Your-first-agent-over-MCP)).

The result is a short path from first install to live data, and a large community of developers who already know the framework.

## What the paid platform adds

### High-volume part traceability and genealogy

**Deep FoaMES**, the high-performance platform, and **Industrial Workbench** carry part-level traceability and genealogy at production volume: every serialised part, batch and lot, across every line and site, for as long as the records must be kept. Both are on the roadmap.

These capabilities sit in the paid platform largely because of what regulation asks of them. Regulated manufacturers keep complete, attributable records for years, answer an auditor or a recall within hours, and show evidence that the system holding those records works as intended. The paid platform includes the validation evidence, retention, support and service levels that make that possible.

### FoaMES for Regulation

**FoaMES for Regulation** (a working name) is the paid offering for manufacturers that handle controlled items and controlled information. It covers:

| Capability | Purpose |
| --- | --- |
| **Export control** | Classify items and technical data under the export regimes that apply to them, and keep controlled material with the people and places allowed to receive it |
| **Technical data marking** | Mark drawings, specifications, work instructions and records with their control and distribution status, and keep that marking with the data wherever it goes |
| **Access restrictions** | Limit who can see and change each record by person, role, program, site and authorisation |

FoaMES for Regulation is on the roadmap for Roastery and Industrial Workbench.

### Pay for scale

Cafe is free at any size for everything it does today. The paid platform is priced to the scale it serves: the number of sites, machines and traced parts, and how long records are kept. A plant pays for the volume and the obligations it actually has, and the price grows with the operation.

## Where to go next

- [Editions](Editions) compares Cafe, Roastery and Industrial Workbench feature by feature.
- To ask about Deep FoaMES, Industrial Workbench or FoaMES for Regulation, [open an issue](https://github.com/CLR-Technologies-Inc/foames/issues/new) titled "Editions enquiry" and CLR Technologies will follow up.
