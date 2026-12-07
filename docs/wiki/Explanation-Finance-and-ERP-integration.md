FoaMES connects the shop floor to the books. Every machine minute, good part, scrap part, stoppage and repair becomes a record your ERP can cost, so finance sees what production actually spent while the work is still running. Plants on ERPNext get the same routing, BOM and valuation integration that SAP plants get today, and adapters for Odoo, Dolibarr and Axelor are next on the roadmap. All of it sits alongside the machine data, OEE and Floor View that people expect from an MES.

This page explains what reaches finance, how it gets there safely, and what a site needs to switch it on.

## Who it is for

- **Manufacturers on ERPNext**, where FoaMES runs on the same Frappe site and posts through ERPNext's own functions.
- **Manufacturers on Odoo, Dolibarr, Axelor and other open-source ERPs**, through adapters on the roadmap that a site can sponsor to bring forward (see [Other ERPs](#other-erps)).
- **Manufacturers on SAP S/4HANA**, through the S/4HANA adapter, with the same posting rules for the confirmations and goods movements listed under [SAP S/4HANA](#sap-s4hana).
- **Controllers and plant accountants** who want actual operating cost, yield and scrap per job without waiting for month end.

## What reaches finance

Each row is on `main` today for ERPNext, and the ERP does the costing with its own rules, rates and accounts.

| On the floor | Becomes in ERPNext | What finance gets |
| --- | --- | --- |
| The stretches a machine ran on a job | **Job Card time logs**, rolled up every ten minutes | **Actual operating cost** on the Work Order, from actual time and the Workstation's hour rate, beside the planned cost from the BOM operations |
| Good and scrap counts | Job Card **completed quantity** and **process loss** | Yield and scrap per operation, priced at the operation that produced them |
| Material issued to a job | **Material Transfer for Manufacture** Stock Entry | WIP that matches what left the stores |
| Finished quantity, with batch or serial numbers | **Manufacture** Stock Entry | Finished goods received at ERPNext's valuation, including operating cost, with the batch or serials traced |
| Continuous consumption | **Material Consumption for Manufacture** Stock Entry | Consumption booked as it happens on long runs |
| Closed downtime records | **Downtime Entries** | Lost hours by reason, ready to price against the Workstation rate |
| Started and finished maintenance work orders | **Asset Repairs** on the machine's Asset | Repair cost and downtime on the asset register once the repair is submitted: switch on **Submit Asset Repairs When Complete** to submit automatically, or review and submit each draft in ERPNext |
| Machine measurements at the end of a job | **Quality Inspections** linked to the Job Card | Inspections judged Accepted or Rejected by ERPNext against the template and submitted when the machine measured every parameter; a template with a visual or manual check leaves a draft for a person to finish. Where the BOM and the Work Order operation both require inspection, end the job in FoaMES, let the inspection post, then submit the card; a Rejected inspection stops the submission when Stock Settings set **Action If Quality Inspection Is Rejected** to Stop, and gives a warning when it is set to Warn |

## Routing and BOM costing

FoaMES reads the ERP's **BOM** (items, quantities, operations, workstations and times) and **Routing** (operations, workstations, sequence and time in minutes) through External References. The standard time and planned cost sit in the ERP; FoaMES supplies the actual time, actual quantities and actual losses from the machines. The difference between the two is the variance a controller reviews: rate, time, yield and scrap, per operation and per job.

The ERP keeps ownership of the cost method. In ERPNext that means the BOM's raw-material basis (valuation rate, price list or last purchase rate), the Workstation hour rate and the Manufacturing Settings for finished-goods valuation all apply exactly as configured. FoaMES gives those rules real numbers to work on.

## The shopfloor snapshot

The **floor snapshot** is one read that describes the plant right now: every machine with its state, current job, counts since the start of the window, latest OEE and downtime, plus open andon calls and work in progress. With ERPNext and **Show Job Cards on the Floor** switched on, each machine also carries the open Job Cards of its Workstation, and a site-wide section lists the open Work Orders, so the jobs accruing cost appear next to the machines doing the work.

The Floor View page renders it for people, the HTTP API serves it to dashboards and the MCP server serves it to AI agents. Each reader sees only the machines their role and permissions allow, so a cost controller, a supervisor and an agent each get the slice that fits their job.

## How postings stay safe

Finance data has to be right once. Every write goes through the adapter's **outbox**:

- **One idempotency key per business event**, so a retried job posts nothing twice.
- **A marker in the documents FoaMES creates**, so an unclear answer from the ERP is checked before anything is resent.
- **Strict order per Job Card or order**, and a failed posting holds the ones behind it until someone fixes the cause.
- **The right permissions**: on ERPNext a posting runs as the user who queued it, so ERPNext's role rules apply to each person. On S/4HANA postings use the communication user set in S4HANA Settings, so SAP applies that user's authorizations; scope it to the postings FoaMES makes.
- **A pause switch** for stock takes and period close, with everything waiting in the queue.
- **Read-only mode**, on by default for a new site: every write waits as a Pending Write until an authorised person signs it, and each signature lands in a hash-chained audit log. Once change control approves a connector, the site can let its writes flow without a signature each time.

The [ERP Outbox Health](Reference-Reports-and-workspaces) report shows failures and the oldest waiting posting for each adapter. See [The outbox and safe writes](Explanation-The-outbox-and-safe-writes) for the full rules.

## SAP S/4HANA

The S/4HANA adapter posts the same floor data the SAP way: partial **production order confirmations** with yield, scrap, machine time as an activity and execution start and end; **goods movements** for issues and receipts; and cancellations through SAP's own reversal actions. It reads orders, routings, BOMs and work centers. A plant that moves between ERPs, or runs SAP at one site and ERPNext at another, keeps one MES and one floor model. See [Connect SAP S/4HANA](How-to-Connect-SAP-S4HANA).

## Other ERPs

The core of FoaMES depends only on Frappe and refers to ERP records through External References, so each ERP gets its own adapter behind the same contract ([The ERP-agnostic core and adapters](Explanation-ERP-agnostic-core-and-adapters), [Write an adapter](How-to-Write-an-adapter)). Adapters talk to the ERP over its network API, which keeps the ERP's own licence on its side of the line.

Next on the adapter roadmap:

| ERP | Connects through | Site requirement |
| --- | --- | --- |
| **Odoo** | The [External JSON-2 API](https://www.odoo.com/documentation/latest/developer/reference/external_api.html), against manufacturing orders, work orders and work centers | An API key for an integration user; Odoo Online sites need a subscription plan that includes external API access |
| **Dolibarr** | Its REST API, against manufacturing orders and BOMs | The REST API module enabled and an API key |
| **Axelor** | Its REST web services, against manufacturing orders and work centers | A user with API access to the production module |

A site that wants one of these sooner can sponsor the adapter: it is built against that site's ERP version and cost setup, then released for everyone under Apache-2.0.

## What a site needs

- **ERPNext and FoaMES on the same site**, a Workstation hour rate on each Workstation, and operations with times on each BOM or Routing. Planned cost comes from those fields and actual cost from FoaMES.
- **Machines sending data** over a webhook, MQTT, OPC UA or Sparkplug B ([Send machine data](How-to-Send-machine-data)).
- **Each machine pointed at its Workstation** and, for repairs, its Asset ([Connect ERPNext](How-to-Connect-ERPNext)).
- **The postings you want switched on** in ERPNext Adapter Settings, starting with **Roll Up Machine Counts to Job Cards**.
- **Signed postings while the ERPNext connector is read-only**: an authorised person signs each Pending Write. Once change control approves the connector, release it as described in [read-only mode](https://github.com/CLR-Technologies-Inc/foames/blob/main/docs/read-only-mode.md); writes held before that still get signed or rejected one by one.

From there, the first Work Order that runs on a connected machine shows actual time, actual operating cost and process loss filled in by the floor.
