FoaMES comes in three editions. Each one builds on the one before it, so a plant can start free on Cafe and move up without changing how its machines, people or ERP connect.

| | **Cafe** | **Roastery** | **Industrial Workbench** |
| --- | --- | --- | --- |
| Edition | Community | Integrated | Enterprise |
| Best for | Teams learning FoaMES, pilots, single lines, contributors | Plants running FoaMES beside their ERP, MES and AI tools every day | Multi-machine and multi-line operations |
| How you get it | Free and open source under Apache-2.0, self-hosted from this repository | Annual subscription per site from CLR Technologies | Annual licence per plant from CLR Technologies, quoted to your site |
| Available | Today, from `main` | By arrangement | By arrangement; items marked *Planned* are on the roadmap |

**Cafe** is the open counter: everything in this repository, free to run and change. **Roastery** is where the beans get processed at scale: the same core with supported integrations, an AI workspace and people to call. **Industrial Workbench** is the shop floor itself: a native edition and the Bael console, both on the roadmap.

## Feature comparison

✓ means included. *Planned* means on the roadmap for that edition.

### MES core

| Feature | Cafe | Roastery | Industrial Workbench |
| --- | :---: | :---: | :---: |
| Machine data over signed webhook, MQTT, OPC UA and Sparkplug B | ✓ | ✓ | ✓ |
| Machine states, downtime and operator reason codes | ✓ | ✓ | ✓ |
| OEE per day or per shift, with silence counted as loss | ✓ | ✓ | ✓ |
| Floor View, andon calls and escalation | ✓ | ✓ | ✓ |
| SPC, preventive maintenance, SOPs and work instructions | ✓ | ✓ | ✓ |
| Finite-capacity scheduling, lineside inventory and material queues | ✓ | ✓ | ✓ |
| Process mining with XES and OCEL 2.0 export | ✓ | ✓ | ✓ |
| Validation (IQ, OQ, PQ, PPQ, CPV), PFMEA, EHS, commissioning, life sciences | ✓ | ✓ | ✓ |
| Building management, process historian and P&ID support | ✓ | ✓ | ✓ |
| Read-only mode with e-signature sign-off and a tamper-evident audit log | ✓ | ✓ | ✓ |
| Role workspaces, dashboards and reports | ✓ | ✓ | ✓ |
| Container images with a CycloneDX SBOM | ✓ | ✓ | ✓ |

### Integration

| Feature | Cafe | Roastery | Industrial Workbench |
| --- | :---: | :---: | :---: |
| ERPNext on the same site | ✓ | ✓ | ✓ |
| Adapters for SAP S/4HANA, Siemens Insights Hub and eleven MES platforms | ✓ alpha | ✓ supported | ✓ supported |
| Adapter onboarding and testing against your own ERP or MES | | ✓ | ✓ |
| A new adapter built for a system you run | | *Planned* | ✓ |
| Validation evidence packages for each release | | *Planned* | ✓ |
| Response-time support from CLR engineers | Community, through Issues | ✓ business hours | ✓ around the clock |

### AI and agents

| Feature | Cafe | Roastery | Industrial Workbench |
| --- | :---: | :---: | :---: |
| MCP server for Claude, Cursor and any MCP client, under normal user permissions | ✓ | ✓ | ✓ |
| Agent Suggestions that people review and act on | ✓ | ✓ | ✓ |
| Equipment and materials agent skills, rated by complexity level | ✓ | ✓ | ✓ |
| Agent benchmark for coding agents on FoaMES tasks | ✓ | ✓ | ✓ |
| AI calls and measurements traced to each unit, batch or lot | *Planned* | ✓ | ✓ |
| Hosted AI workspace for your team | | ✓ | ✓ |

### Industrial Workbench

| Feature | Cafe | Roastery | Industrial Workbench |
| --- | :---: | :---: | :---: |
| Native edition | | | *Planned* |
| **Bael** console | | | *Planned* |

## Chat interfaces

Three chat interfaces are on the roadmap.

| Interface | Made for | Cafe | Roastery | Industrial Workbench |
| --- | --- | :---: | :---: | :---: |
| **Simplified** | People | *Planned* | *Planned* | *Planned* |
| **Technical** | Engineers | | *Planned* | *Planned* |
| **Agentic** | AI agents | | | *Planned* |

## Choosing an edition

- Start on **Cafe** to learn FoaMES, run a pilot line or build on the code. [Tutorial 1](Tutorial-1-Install-FoaMES) gets a site running.
- Move to **Roastery** when FoaMES runs beside your ERP or MES every day and you want supported adapters, an AI workspace and engineers to call.
- Move to **Industrial Workbench** for the native edition and the Bael console.

To ask about Roastery or Industrial Workbench, [open an issue](https://github.com/CLR-Technologies-Inc/foames/issues/new) titled "Editions enquiry" and CLR Technologies will follow up.

Cafe stays complete and free: every feature with a ✓ in the Cafe column is on `main` under Apache-2.0, and the [Home](Home) page lists what it does today.

Prices for each edition, hosting choices and FoaMES for Regulation are on [Pricing](Pricing).
