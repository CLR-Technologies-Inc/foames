FoaMES has two lines of offering. **FoaMES Commercial** serves manufacturers who want a modern MES beside a lower-cost ERP, from a free self-hosted install to a fully custom enterprise build. **FoaMES for Regulation** (a working name) serves manufacturers who handle controlled items and controlled information, hosted in government-grade cloud regions or installed on premises. Every offer runs the same data model, APIs and integrations, so a plant moves between them without rebuilding what it has connected.

Prices on this page are indicative 2026 list prices in US dollars, before tax. A written quote sets the final price for each site. Items marked *Planned* are on the roadmap; [Editions](Editions) lists what each edition includes today.

## At a glance

| Offer | Line | How it runs | Price |
| --- | --- | --- | --- |
| **Cafe** (Community) | Commercial | Your own server or cloud, from Docker or a Frappe bench | **Free**, Apache-2.0 |
| **Roastery hosted, shared** | Commercial | A site on a shared, managed pool | **$299** per site per month |
| **Roastery hosted, dedicated** | Commercial | Your own managed site, small / medium / large | **$799 / $1,990 / $4,990** per site per month |
| **Industrial Workbench** | Commercial | Full custom build for your operation, hosted or on premises | Build quoted per scope, typically **from $150,000**; licence **from $60,000** per plant per year |
| **Regulation hosted** | Regulation | Dedicated site in a US government cloud region, small / medium / large | **$1,490 / $2,990 / $6,990** per site per month |
| **Regulation on premises** | Regulation | Your enclave, your hardware or a partner hardware bundle | **$1,190 / $2,190 / $4,490** per site per month, billed annually, plus installation and qualification **from $24,000** |

Scale meters on every paid offer: **$10 to $15 per connected machine** above the tier allowance, and **$0.50 per GB-month** for event history kept beyond 12 months.

## FoaMES Commercial

### Cafe: free to download, run and learn

Cafe is everything in this repository, free under [Apache-2.0](Explanation-Why-Apache-2.0). It suits three groups:

- **Learners and evaluators** who want to see how an MES works from the inside: `./bench.sh up` from `docker/` builds a working site, and [Tutorial 1](Tutorial-1-Install-FoaMES) walks through it.
- **Existing manufacturers testing the platform** on one line before a wider rollout. [Read-only mode](https://github.com/CLR-Technologies-Inc/foames/blob/main/docs/read-only-mode.md) lets the pilot read machines and the ERP first, and every write waits for a person's e-signature.
- **Manufacturers moving to a lower-cost ERP.** FoaMES runs beside [ERPNext](How-to-Connect-ERPNext) on one site, and its adapters read from SAP S/4HANA and other systems during the move, so production keeps reporting while the ERP changes underneath.

**What Cafe costs to run.** A small plant (up to about 25 users and 25 machines) fits on one 2 vCPU virtual machine. CLR's own reference ERPNext site on a 2 vCPU burstable VM ran at **$57.74 per 30 days** of public-cloud usage in 2026. With offsite backups, monitoring, email and a larger disk, a production-ready small site costs about **$85 to $120 a month** in infrastructure on the major clouds and value hosts ([cost table](#choose-your-sky)), plus an hour or two a month of your own team's time.

Container images and their SBOMs publish to the GitHub Container Registry, where [public packages carry no storage or transfer charge](https://docs.github.com/en/billing/concepts/product-billing/github-packages), so Cafe reaches any number of plants at no marginal cost to CLR. Community support runs through [Issues](https://github.com/CLR-Technologies-Inc/foames/issues).

### Roastery hosted: we run it, you use it

CLR Technologies runs the site, keeps it patched, backs it up, tests restores and watches it around the clock. Each hosted site can include ERPNext on the same site.

| Tier | Plant profile | Users | Connected machines | Data | Price per site per month |
| --- | --- | --- | --- | --- | --- |
| Shared | Single line, pilots | up to 25 | up to 25 | 100 GB | **$299** |
| Small | Single line or small plant | up to 25 | up to 25 | 100 GB | **$799** |
| Medium | Multi-line plant | up to 100 | up to 150 | 250 GB | **$1,990** |
| Large (high availability) | High-volume or multi-site | up to 300 | up to 500 | 600 GB | **$4,990** |

### Industrial Workbench: the full custom build

Industrial Workbench is the enterprise edition: the native edition and the **Bael** console (both *Planned*), plus a build shaped to your operation, your machines and your systems. Each engagement is its own project with its own price:

- **Build fee**, quoted per scope at a 70% gross-margin target. Engagements typically start **from $150,000**, against $250,000 to $500,000 of three-year cost for a conventional on-premises MES at a single 20 to 30 machine plant ([industry estimate](https://www.symestic.com/en-us/blog/mes/mes-costs)).
- **Annual licence per plant, from $60,000**, covering updates, validation evidence for each release and support around the clock.
- **Hosting** on any cloud in [Choose your sky](#choose-your-sky), or on your own hardware.

Industrial Workbench pays for scale: the price follows the number of plants, machines and traced parts, and the length of time records must be kept.

## FoaMES for Regulation

FoaMES for Regulation adds the controls that regulated and export-controlled manufacturing requires (all *Planned*):

| Capability | Purpose |
| --- | --- |
| **Export control** | Classify items and technical data under the regimes that apply, and keep controlled material with the people and places allowed to receive it |
| **Technical data marking** | Control and distribution markings that stay with drawings, procedures, test data and records on screen, in print and in every export |
| **Access restrictions** | Access by person, role, program, site and authorisation, with every access to a controlled record logged |
| **Domain and regulatory packs** | An industry's vocabulary, records, gates and evidence packages, and a jurisdiction's regimes, applied to the FoaMES data model |
| **AI inside the boundary** | Agents read controlled records only through endpoints inside the same boundary |

### Hosted

Each regulated customer gets a dedicated site in **AWS GovCloud (US)** or **Azure Government**, operated by screened US persons, with customer-managed encryption keys and retained audit logs.

| Tier | Users | Connected machines | Price per site per month |
| --- | --- | --- | --- |
| Small | up to 25 | up to 25 | **$1,490** |
| Medium | up to 100 | up to 150 | **$2,990** |
| Large (high availability) | up to 300 | up to 500 | **$6,990** |

Program costs for certifications such as CMMC Level 2 or NIST SP 800-171 assessments sit with the customer's assessor and counsel, and CLR supplies the evidence those assessments ask for.

### On premises

The same software inside your own enclave. The licence covers updates, validation evidence for each release and support; you run the hardware.

| Tier | Licence per site per month, billed annually |
| --- | --- |
| Small | **$1,190** |
| Medium | **$2,190** |
| Large (high availability) | **$4,490** |

**Installation and qualification**, from **$24,000** one time: installation on your hardware, IQ and OQ evidence, and a restore test.

### Equipment: bring your own, or take the partner bundle

A small regulated plant (about 25 machines) needs roughly the following. Approximate one-time prices:

| Item | Quantity | Approximate cost |
| --- | --- | --- |
| Rack server for the FoaMES site (a high-availability pair) | 2 | $10,000 to $24,000 ([example: 1U server with a 12-core CPU at about $4,900](https://www.newegg.com/p/N82E16859995085)) |
| Industrial edge gateways for machine data | 3 to 5 | $2,000 to $9,000 (about $700 to $1,800 each, for example [Siemens IOT2050](https://au.rs-online.com/web/p/iot-gateways/2017731) or [Moxa UC-8220](https://uk.rs-online.com/web/p/iot-gateways/0620707)) |
| Managed industrial switch and firewall | 1 set | $2,000 to $8,000 (estimate) |
| Operator stations or rugged tablets | 5 | $2,500 to $7,500 (estimate) |
| Uninterruptible power supply | 1 | $1,000 to $3,000 (estimate) |
| **Total** | | **about $18,000 to $52,000**, or about $300 to $870 a month over five years |

- **Bring your own equipment.** Use hardware you already own or buy through your usual suppliers. CLR publishes the minimum specification and qualifies the installation.
- **Partner hardware bundle.** The same list, delivered pre-configured, imaged and tested, with warranty and replacement handled through a distribution partner. Quoted per site.

## Choose your sky

Whether your forecast reads azure skies as far as the eye can see, clear weather over the eastern regions, or a whole alphabet of clouds on the horizon, FoaMES runs where you choose. Hosted prices stay the same on every provider in the full-support group, because the list prices are set on the highest-cost basis.

| Provider | Support | Small infra / all-in | Medium infra / all-in | Large infra / all-in |
| --- | --- | --- | --- | --- |
| Amazon Web Services (us-east-1) | Full | $115 / $235 | $376 / $616 | $1,085 / $1,565 |
| Microsoft Azure (East US) | Full | $116 / $236 | $373 / $613 | $1,078 / $1,558 |
| Google Cloud (us-central1) | Full | $94 / $214 | $326 / $566 | $978 / $1,458 |
| DigitalOcean | Standard | $115 / $235 | $370 / $610 | $1,334 / $1,814 |
| Hetzner | Standard | $92 / $212 | $249 / $609 | $613 / $1,333 |
| AWS GovCloud (US) or Azure Government, regulated | Full | $249 / $429 | $556 / $916 | $1,394 / $2,114 |

*Infra* is the monthly cloud bill at on-demand list prices. *All-in* adds operations time at $120 an hour (1, 2 and 4 hours a month for small, medium and large, more where the database is self-managed, and 1.5 times for regulated sites). One-year reserved pricing on the three largest clouds cuts the infrastructure lines by roughly 30 to 40%.

- **Full support** covers AWS, Azure and Google Cloud, including the government regions for FoaMES for Regulation. CLR engineers provision, monitor and restore on these providers.
- **Standard support** covers DigitalOcean, Hetzner, OVHcloud, Scaleway, Heroku and similar platforms. These suit plants that want lower infrastructure cost or data residency outside the United States, and most customers who choose them are based in Europe and elsewhere. CLR supports the FoaMES site on them during business hours; the provider's own support covers the platform. Heroku now offers new enterprise contracts [only in limited cases](https://www.heroku.com/blog/an-update-on-heroku/), so self-serve accounts fit there best.

Amazon Web Services, AWS, Microsoft Azure, Google Cloud, DigitalOcean, Hetzner, OVHcloud, Scaleway, Heroku, SAP, Siemens and Moxa are trademarks of their owners. They appear here only to identify where FoaMES runs and which equipment it works with; CLR Technologies is independent of these companies, and none of them has reviewed or endorsed this page.

## Unit economics

This section explains the business model for investors and for buyers who want to see how the prices are built.

### Gross margin by offer

Every paid price is set from its cost at a target gross margin of about 70%, using AWS, the highest-cost major cloud, as the cost basis.

| Offer | Monthly cost to serve | List price | Gross margin |
| --- | --- | --- | --- |
| Roastery shared (20 sites per pool) | $93 | $299 | 69% |
| Roastery small | $235 | $799 | 71% |
| Roastery medium | $616 | $1,990 | 69% |
| Roastery large | $1,565 | $4,990 | 69% |
| Regulation hosted small | $429 | $1,490 | 71% |
| Regulation hosted medium | $916 | $2,990 | 69% |
| Regulation hosted large | $2,114 | $6,990 | 70% |
| Extra connected machine | about $2.20 to $2.50 | $10 to $15 | 75% to 85% |
| Event history beyond 12 months | $0.10 to $0.25 per GB-month | $0.50 per GB-month | 50% to 80% |

Calibrated against the reference ERPNext site above, a small dedicated site costs about $205 a month all-in, which lifts the small tier's margin to about 74%. Plants on Google Cloud or Hetzner earn a few points more.

Private B2B software companies report gross retention near 90% and net revenue retention above 100% ([KeyBanc Capital Markets and Sapphire Ventures, 2025](https://info.sapphireventures.com/2025-keybanc-capital-markets-sapphire-ventures-saas-survey)); the median net retention for companies with $25,000 to $50,000 contracts is 102% ([SaaS Capital, 2025](https://www.saas-capital.com/research/saas-retention-benchmarks-for-private-b2b-companies/)). AI-native software companies run gross margins about 5 points below their software peers ([Growth Unhinged, 2025 survey of 800+ companies](https://www.growthunhinged.com/p/2025-saas-benchmarks-report)), and a 70% target leaves room for agent and model costs.

### One medium plant, worked through

| Line | Value | Basis |
| --- | --- | --- |
| Annual recurring revenue | $23,880 | $1,990 × 12 |
| Annual gross profit | $16,500 | 69% |
| Expansion: 50 more machines | +$7,500 a year | $12.50 × 50 × 12, at about 80% margin |
| Customer acquisition cost | $12,000 | Assumption for an inside-sales motion |
| CAC payback | about 9 months | $12,000 ÷ $1,375 monthly gross profit |
| Five-year gross profit at 90% gross retention | about $67,500 | $16,500 × (1 + 0.9 + 0.81 + 0.73 + 0.66) |
| Lifetime value to CAC | about 5.6 | $67,500 ÷ $12,000 |

For comparison, private software companies expected account-executive payback periods of about 18 months by 2026 ([KeyBanc and Sapphire](https://info.sapphireventures.com/2025-keybanc-capital-markets-sapphire-ventures-saas-survey)). Machine meters drive expansion: plants add lines and machines over time, and each machine adds revenue at a higher margin than the base site.

### The free tier as the funnel

Cafe costs CLR almost nothing per install, so every free plant is an option on a paid one. A sensitivity view, with no forecast implied:

| Self-hosted plants | Convert to Roastery medium at 1% | at 3% | at 5% |
| --- | --- | --- | --- |
| 500 | $119,400 ARR | $358,200 ARR | $597,000 ARR |
| 2,000 | $477,600 ARR | $1,432,800 ARR | $2,388,000 ARR |

### What the buyer saves

A three-year view for one plant with about 25 to 150 machines:

| Approach | Three-year software and hosting cost | Basis |
| --- | --- | --- |
| Conventional on-premises MES | $250,000 to $500,000 | [Vendor industry estimate](https://www.symestic.com/en-us/blog/mes/mes-costs), one plant, 20 to 30 machines |
| Mid-market cloud ERP alone | about $224,000 | Median NetSuite contract of $74,817 a year across 1,508 purchases ([Vendr, 2026](https://www.vendr.com/buyer-guides/netsuite)) |
| FoaMES Roastery medium with ERPNext on the same site | $71,640 | $1,990 × 36 |
| FoaMES Cafe with ERPNext, self-hosted | about $3,000 to $4,500 plus your team's time | $85 to $120 infrastructure × 36 |

Generic ERPNext hosting starts from $10 a month per site ([Frappe Cloud](https://frappe.io/cloud/pricing)). FoaMES prices sit above that anchor because they carry the MES, traceability, regulation and support on top of the ERP.

## How prices were built

- Cloud prices are on-demand list prices checked on 10 and 11 December 2026, at 730 hours a month, with no reserved discounts and no tax. Sources include [Google Cloud SQL pricing](https://cloud.google.com/sql/pricing), [DigitalOcean droplet pricing](https://www.digitalocean.com/pricing/droplets), [DigitalOcean managed MySQL pricing](https://docs.digitalocean.com/products/databases/mysql/details/pricing/), the [Hetzner 2026 price adjustment](https://docs.hetzner.com/general/infrastructure-and-availability/price-adjustment/) and [AWS GovCloud pricing analysis](https://atonementlicensing.com/blog/aws-govcloud-pricing/).
- Operations time is priced at $120 an hour.
- Hardware ranges are single-unit list prices from the linked retailers, converted to US dollars and rounded; lines marked *estimate* are typical market ranges.
- Benchmarks come from the linked surveys and buyer data; vendor-published estimates are labelled as such.

## Ask for a quote

[Open an issue](https://github.com/CLR-Technologies-Inc/foames/issues/new) titled "Pricing enquiry" with your plant size, number of machines, preferred cloud or on-premises, and whether FoaMES for Regulation applies. CLR Technologies will follow up with a written quote.
