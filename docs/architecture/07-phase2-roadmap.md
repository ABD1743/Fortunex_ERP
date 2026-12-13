# 8. Phase-2 Roadmap — building the Fortunex Order Life Cycle

**Version:** 1.0 · 2026-12-10 · **Status:** for approval by Management and the ERP lead
**Follows:** *Fortunex ORDER LIFE CYCLE (Mozart)* workbook, 18 Nov 2026. It has 78 steps across stages F01–F21 and X1–X3, plus timed rules R01–R41, buyer rules, a document chain and open points. Step IDs (MER-02, COM-04 …) and rule IDs (R01 …) below are the workbook's.
**Builds on:** [Roadmap v2.0](05-roadmap.md) (month view), [MVP DB design v1.0](06-mvp-database-design.md), [ADR-0001 Replace Mozart](../adr/0001-replace-mozart.md).

Phase 1 (week 1) delivered the platform foundation. Phase 2 builds the business: every lifecycle step, module by module, until Mozart is switched off. This document says **exactly what to build next, in what order, and when each piece is done**.

---

## 1. Where the repository stands (audit, 2026-12-10)

| Area | Built in Phase 1 | Not built yet |
|---|---|---|
| Tenancy | Tenant group, 7 companies, Dhaka location, PostgreSQL row-level security | Business calendar, fiscal years |
| Identity | Entra ID sign-in, provisioned users, company access, active company | Roles, permissions, data scopes (business team / customer), delegation, admin screens |
| Audit | Append-only, partitioned, hash-chained log; automatic model audit | Audit timeline API/UI per record |
| Platform services | Problem errors, correlation ids, JSON logs, health, OpenAPI | **Approval engine (SOP Day-N + escalation)**, numbering series, attachments/Blob, notifications (in-app + e-mail via Graph), outbox + worker (Celery/Redis), import framework, `core.external_ref` |
| Masters | — | Party, payment/price terms, season, colour, size, UoM, HS/duty, business team, factory profile, item master |
| Business modules | — (empty `fortunex/modules/`) | All 78 lifecycle steps |
| Web | Shell, sign-in, company switcher, Home, Companies | List page, record page, approval inbox, attachments panel, import wizard |
| Ops | CI (lint, types, boundaries, 42 tests, OpenAPI, image, Bicep), Bicep for Azure | First Azure deployment, deploy pipeline, Redis, Blob storage, Front Door |

**Lifecycle coverage today: 0 of 78 steps.** Everything below is new work.

---

## 2. Why the build order differs from the lifecycle order

The lifecycle runs F01 → F21. We **build** in this order:

```
① Platform completion ─► ② Masters ─► ③ Order spine F05/F07/F08/F10 (+X1, X2)  ══► pilot team leaves Mozart
                                     ─► ④ CMPT F09 + F12 revision ─► ⑤ Production & Quality F11–F13
                                     ─► ⑥ Commercial & Logistics F14–F20 (gates 01–15) ══► Commercial leaves Excel
                                     ─► ⑦ Upstream F01–F06 (Design, PD, Sampling, Technical, Retail Link) ══► all teams leave Mozart
                                     ─► ⑧ Finance F21 ══► Tally fed only by Fortunex ERP
                                     ─► ⑨ HR, documents, Simba, portals ─► ⑩ AI, analytics, decommission Mozart
```

1. **Every downstream document descends from the Sale Order.** The document chain (Sale Order → Costing → CBD → BOM/RMPO → SC/GMPO → vendor invoice → CI → bank → bills → contract P&L) cannot exist without F07–F10. Upstream sampling (F01–F04) feeds the order spine, but the spine runs without it: a confirmed buyer PO is enough to start.
2. **The team-by-team cut-over (ADR-0001) moves the order spine first.** A pilot team can leave Mozart once F07–F10 work, even while its sampling stays in Mozart for a few weeks.
3. **Commercial has the most manual work today.** Excel trackers, bank charts, ISF sheets and trucker lists, with USD 5–10k ISF penalties at stake. It is built second, straight after the spine it depends on.
4. **Finance comes last** because it needs real invoices, bills and receipts from F16–F20. Tally Prime stays the book of accounts until then (ACC-07).

---

## 3. Phase-2 plan at a glance

Two-week sprints. Dates assume the current team of 7–8 developers ([05 §Assumed team](05-roadmap.md)).

| # | Package (module) | Lifecycle stages / steps | Sprint | Dates | Cut-over milestone |
|---|---|---|---|---|---|
| P2.1 | Platform completion | R41 (approvals), X2 (alerts) | S1 | 14–24 Dec 2026 | — |
| P2.2 | Masters & Administration | Prerequisite for F01–F21; COM-01 data | S1 | 14–24 Dec | Masters signed off by Commercial |
| P2.3 | Sale Order | F05 MER-01 · F07 MER-02, MER-03 · X1 MER-11 · RL-05 check | S2 | 28 Dec–8 Jan | — |
| P2.4 | Order Costing | F08 MER-04, MER-05, MGT-02 | S2 | 28 Dec–8 Jan | — |
| P2.5 | Sourcing: allocation, Sales Contract / GMPO, CBD | F10 PRM-02, MER-09, COM-02, MGT-03 · X1 SC revision | S2 | 28 Dec–8 Jan | — |
| P2.6 | Critical path (T&A) engine | X2 PRM-08 (part), MGT-05 (part) · R10–R14 | S2 | 28 Dec–8 Jan | — |
| P2.7 | MVP reporting, migration, go-live | Contract summary, approvals, delays | S2 | go-live **11 Jan 2027** | **Pilot team off Mozart** |
| P2.8 | CMPT materials | F09 MER-06/07/08, AUD-01 · F11 PRM-03 · F12 PRM-06 · R03, R04, R16 | S3 | 11–22 Jan | CMPT team (Rani) off Mozart |
| P2.9 | Production follow-up | F11 MER-10, TQA-05, PRM-01, PRM-04 · F12 TQA-09, PRM-05 · X2 PRM-08 | S4 | 25 Jan–5 Feb | — |
| P2.10 | Quality | F13 TQA-06/07/08, PRM-07 · R22 | S5 | 8–19 Feb | — |
| P2.11 | Commercial & Logistics | F14–F20, all COM-03…15, MGT-04, MER-12 · gates 01–15 · R17–R40 | S4–S6 | 25 Jan–5 Mar | **Commercial runs only in ERP (8 Mar)**; 2 more teams off Mozart |
| P2.12 | Design, PD & Sampling (+ Technical) | F01–F05: DES-01, PD-01…14, TQA-01…04, MGT-01 · R06–R09, R15 | S7–S8 | 8 Mar–2 Apr | — |
| P2.13 | Walmart Retail Link | F06 RL-01…05 | S8 | 22 Mar–2 Apr | **All merchandising & PD teams off Mozart (5 Apr)** |
| P2.14 | Finance & order closing | F21 ACC-01…07, PRM-09 · X1 claims | S9–S10 | 5 Apr–30 Apr | **Finance off Mozart; Tally fed only by ERP (1 May)** |
| P2.15 | HR, document automation, integrations | X3 documents; Simba; factory portal | S11–S12 | 3–28 May | **Mozart read-only** |
| P2.16 | AI, analytics, hardening | MGT-05 dashboards; AI on PD-02, MER-02, COM-07 | S13 | 31 May–25 Jun | **Mozart decommissioned** |

---

## 4. Module by module — what to build

Each package lists the lifecycle steps, what to build (data, services, screens), the rules it must enforce, and when it counts as done. Tables named in P2.1–P2.7 follow [06-mvp-database-design.md](06-mvp-database-design.md). Later packages get their own design section (§7.x) in that document before their sprint starts.

### P2.1 Platform completion — Sprint 1 (start Monday 14 Dec)

Every lifecycle step needs approvals, numbers, documents and alerts. Build these once, here.

| Build | Detail | Serves |
|---|---|---|
| Roles & permissions | 18 SOP roles (Management, BH, MM, Merchant, Data Entry, Audit, Commercial Head/Exec, Accounts Head/Exec, QA, RL team, Technical …); permission catalogue per module; `adm.data_scope` (ALL, BUSINESS_TEAM, CUSTOMER, OWN); delegation while on leave | Every step's "Owner" column |
| Business teams | `core.business_team` + members (Vandana, Amit, Rani, Reema, Saifur, Rupa, Arun); team filter on every list | Buyer rules sheet |
| **Approval engine** | `core.approval_policy` / `request` / `step`; maker ≠ checker; due on the business day (Day 1 / Day 2) against `core.business_calendar`; reminder at due time; **escalation to Management the next business day**; approve/reject/return with comment; approval inbox | R01–R05, **R41**, MER-03/05, AUD-01, MGT-02/03/04 |
| Numbering | Series per doc type with GROUP / COMPANY scope; tokens `{EP}{BUYER}{FACTORY}{YY}{SEQ}`; number assigned on submit (gap-free) | SC `FL-WAL-SSL-26110`, SO, costing, BOM, RMPO, IC … |
| Attachments | Azure Blob (private; uploads through the API, signed 5-minute downloads), malware scan, versions, `core.document_type` (buyer tech pack, PO, QA report, technical, signed SC, stuffing report, POD …) | #32 and every "upload" step |
| Notifications | In-app inbox + e-mail through Microsoft Graph; daily "upcoming activities" digest per user | X2, every "Sent to" column |
| Outbox + worker | Transactional outbox; Celery worker + beat on Azure Cache for Redis; jobs: escalation (every 15 min), digest (daily 07:00 Dhaka), audit seal (existing) | Events between modules |
| Import framework | `mig` staging tables, row validation, error report download, `core.external_ref`, re-runnable batches | Mozart/Excel migration; buyer PO import |
| Web building blocks | List page (filter, sort, column chooser, Excel export), record page with command bar, approval panel, audit timeline, attachments panel, import wizard | All screens below |
| First Azure deployment | Deploy dev from `main`; staging; pipeline with migrate job | Everything |

**Done when:** a test document can be submitted, approved, rejected and escalated on the next business day. Its number comes from a series, files attach to it, and an e-mail reaches the approver. All of this runs on the Azure dev environment.

### P2.2 Masters & Administration — Sprint 1 (parallel)

| Build | Detail |
|---|---|
| Party | Stable short codes (`WAL`, `AERO`, `SIM` …), roles (customer, brand, end customer, factory, material supplier, forwarder, carrier, broker, trucker, CFS, bank, test lab, inspection agency, courier), addresses incl. DC/warehouse, contacts, bank accounts (two per factory for Arvind case), **approval before ACTIVE**, duplicate check (Walmart ×4, YKK ×3) |
| Terms | Structured payment terms (type, advance %, days, base event: invoice / BL / ROG / delivery / documents); the 38 existing strings mapped one by one (e.g. "NET 85 FROM BOL DATE" → OPEN_ACCOUNT, 85, BL); price terms FOB / DDP / LDP / FCA |
| Product masters | Seasons incl. buyer calendars (`FALL 2026`, `S1-26`, `C3A-25`), ~600 colours, ~670 size rows incl. pack sizes (`ASST (P07)`), UoM, categories, garment types |
| Duty | HS code by destination with duty % and additional tariff %, effective-dated (COM-01 data) |
| Factory profile | Capabilities, capacity, location, approval status, sister concern (Simba) |
| Administration screens | Users, company access, roles, data scopes, approval policies, numbering, calendars, business rules (44 keys) |
| Migration | Party master FINAL + Mozart export, payment terms, quick-setup masters, HS & duty file |

**Done when:** Commercial signs off the cleaned party list. Every party used by an open SC has a code and a structured payment term.

**Progress (2026-12-11):** first part **done** — Party (buyers, brands, suppliers, factories and the other roles) with approval before ACTIVE (policy `PARTY`), duplicate check (name key, trigram similarity, tax id) with audited confirmation, hold / block / merge, address book, contacts, factory profile and compliance certificates, supplier profile; seasons with buyer calendars; ISO currencies and countries, group exchange rates; API and six screens. [Developer guide](../modules/master-data.md), DB [§7.4](06-mvp-database-design.md#74-schema-core--reference-data-and-masters). Still to build: payment / price terms, colours, sizes, UoM, categories, HS & duty, business teams, party bank accounts (with the SC), administration screens, Mozart party import.

### P2.3 Sale Order — Sprint 2

| Lifecycle step | What to build |
|---|---|
| **MER-01** Projection & confirmation (F05) | `order_basis` PROJECTION vs CONFIRMED; projection quantities are kept separate and never count as POs |
| **MER-02** Sale Order entry (F07) | Header with selling entity, customer, end customer, brand, season, **order type FOB/CMPT chosen per order**, price term FOB/DDP, payment term, merchant, business team. Styles, then deliveries (one buyer PO / channel / destination / ex-factory date each), then packs and ratios, then colour × size breakdown. Price per piece / pack / carton / dozen (#42) |
| Buyer PO import (#41) | **Import the existing 29-column Sales Order template** (PARTY … ORDER_TYPE, EX-FACTORY_DATE): one file creates one Sale Order with its deliveries and breakdown. Pack rows (`ASST (Pxx)`) are resolved to pieces through the pack ratio. The import repeats the template's own **Check** sheet: PDF qty, pieces, amount and difference per PO must reconcile before submit. PO 09839-00 is the regression case: 7,585 packs → 79,261 pcs, USD 336,859.25. Walmart pack-details file next; buyer PO PDFs and other formats are read by the AI pipeline in the same sprint ([08 §9.1](08-ai-native-architecture.md#91-order-life-cycle-ai-automation-analysis)), producing a draft that passes the same Check-sheet reconciliation. **Wal-Mart packs are kept, not only their totals** (assortment, item no., UPC, cartons, carton weight and size), because the packing list and invoice are built from them ([09 §9](09-shipping-documents.md#9-delivery-and-replacing-the-tool)) |
| **MER-03** Approval (Day 1) | Policy SALE_ORDER: BH/MM of the team, Day 1, R41 escalation |
| **RL-05** PO check (Walmart) | Compare the received PO against the approved quote/projection; differences listed before the Sale Order is submitted |
| **MER-11** Buyer PO revision (X1) | Revise an approved Sale Order: snapshot + diff (qty, price, date, colour/size), Management approval, notice to Production and Commercial, revision number and date |

Screens: Sale Order list (team, buyer, season, status, ex-factory), Sale Order record with delivery grid and size matrix, import wizard, revision compare.
**Done when:** the three Catalyst POs in `Sales_Order_POs_09838_09839_09992.xlsx` import and reconcile to the cent and piece. One Sale Order is approved Day 1, a late approval escalates, and a revision shows its diff and needs Management.

### P2.4 Order Costing — Sprint 2

| Lifecycle step | What to build |
|---|---|
| **MER-04** Costing entry (F08) | Order costing per Sale Order style: sale price, factory price (FOB price or CMPT rate), cost lines (fabric, trims, CM/CMPT, wash, testing) with `supplied_by` FACTORY/FORTUNEX, **internal expense tab** (freight, duty, tariff, finance, commercial reserves; hidden by permission, never printed on factory documents), margin amount and % |
| **MER-05** 1st approval | BH/MM, Day 1 |
| **MGT-02** 2nd approval | Management, Day 1 (R02) |
| Copy from development costing (PD-14) | Field ready now; works once P2.12 delivers development costing |

**Done when:** a costing moves through both approvals. A merchant without the internal-expense permission can't see the reserves on screen, in the API or in an export. The margin on the costing matches the Excel final-cost format for three sample styles.

### P2.5 Sourcing: factory allocation, Sales Contract / GMPO, CBD — Sprint 2

| Lifecycle step | What to build |
|---|---|
| **PRM-02** Factory allocation | Team Leader proposes factory per style/delivery; Management approves; SC lines only for approved allocations |
| **MER-09** CBD handover | CBD created from the approved costing (FOB) or BOM (CMPT, after P2.8): per style sale price, factory price, material cost and freight / duty / tariff / finance reserves. Commercial is notified automatically |
| **COM-02** CBD check & SC/GMPO | Commercial checks CBD (alert if freight & duty reserve not sufficient); SC with 20–30 styles; lines per buyer PO/delivery; **projection SC** with later mapping and balance (#35); **buyer PO ↔ SC match**; two factory bank accounts; group-wide serial `{EP}-{BUYER}-{FACTORY}-{YY}{SEQ}` |
| **MGT-03** GMPO approval | Management, Day 2 (R05); SC PDF prints **Rev n + date** (banks reject without it) |
| X1 SC / GMPO revision | Snapshot + diff, trigger (buyer PO revision, actual PI, price, qty, date), Management approval, new Rev n |
| R17 | Alert if SC not issued 1 day after CBD check |

**Done when:** `FL-WAL-SSL-26xx Rev 0` prints from an approved costing. A revision prints `Rev 1` with its date. The sum of SC quantities can't exceed delivery quantity plus the buyer tolerance.

### P2.6 Critical path (T&A) engine — Sprint 2

- Buyer-wise templates (decision 18 Nov). Bulk: woven 90 days, knit 75, denim 100, sweater 120, chase 45 (R10–R14). Sampling templates (77/92 days, R07/R08) load in P2.12.
- Plan per Sale Order: planned / revised / actual dates, owner, delay reason, alert rule.
- Alerts: delay alert to the manager; "upcoming activities" in the daily digest.

**Done when:** a Walmart sweater order gets a 120-day plan from its order date. An overdue task appears in the delay report and in its owner's digest.

### P2.7 MVP reporting, migration and go-live — Sprint 2 end

- `rpt.mv_contract_summary`: entity × buyer × factory × SC, qty/value, shipped (from history until P2.11), open, fulfilment %. It replaces the Contract Summary workbook.
- Open approvals (pending / escalated by approver), T&A delays, order book.
- Migration: all open SCs (≈519 active lines, USD 60.1 M / 10.6 M pcs must reconcile), the pilot team's open Sale Orders and costings from the Mozart export.
- UAT with the pilot team, 300-user load test, permission-matrix test, go-live. Mozart is frozen for the pilot team.

**Milestone (11 Jan 2027): the pilot team enters no new orders in Mozart.**

### P2.8 CMPT materials — Sprint 3

| Lifecycle step | What to build |
|---|---|
| Item master | Fabric, yarn, trims, accessories, packing; specs per category (composition, GSM, width, zipper gauge, button ligne, carton ply); supplier items |
| **MER-06** BOM (CMPT only) | One-click BOM from the approved costing's FORTUNEX lines; **From supplier / From Fortunex** columns (#28); size-wise excess for small quantities (#34); BOM print |
| **AUD-01** BOM 1st approval | Audit, then BH/MM (R03, Day 2) |
| **MER-07 / MER-08** RMPO | Supplier PO from the approved BOM; supplier PI capture; **advance TT recorded supplier-wise and item-wise** against the order; BH/MM approval (R04) |
| **PRM-03** Material bookings | Bookings and price negotiation linked to BOM lines; Walmart sweater rule: 80% greige booked |
| **PRM-06** CBD / SC revision to actual PI | **Alert 3 weeks before delivery on every CMPT order** (R16) to merchant and senior management; revision of CBD and SC to actual PI values; summary report of revised vs original (stops factory over-payment) |

**Blocked by:** open point 4. The CMPT material flow (BOM → RMPO → delivery to factory → reconciliation) must be written by Production / Team Rani before the sprint.
**Done when:** a Rani denim CMPT order goes costing → BOM (Audit → BH/MM) → RMPO with PI and advance TT, and the R16 alert fires on the test date.

### P2.9 Production follow-up — Sprint 4

| Lifecycle step | What to build |
|---|---|
| **MER-10** Production file handover | Checklist per order (tech pack, approvals, BOM, trims) handed to production merchant and factory |
| **PRM-01** Order consolidation & price check | Consolidated order view per factory with price check against CBD |
| **TQA-05** Bulk material approvals | Colour/quality submissions; rejected material creates a corrective task |
| **PRM-04** Production plan | Factory and laundry plan against delivery date |
| **TQA-09 / PRM-05** Daily production | Process-wise daily entry (cutting, sewing, finishing, wash, pack) with rejects; cumulative and balance; buyer-filtered report per merchant (#31) |
| Packing specification | Piece weight, carton tare and carton size per style, factory and size; imports the style master of Commercial's browser tool; used by shipment projection, container costing, packing lists and Retail Link ([09 §5](09-shipping-documents.md#5-data-model)) |
| **PRM-08** PO / shipment tracker | ETA, final-inspection date from T&A, weekly buyer-wise status with latest remark (#30, #31) |

**Done when:** a factory's daily output for a week rolls up into cumulative/balance per PO, and the weekly status report exports for one buyer.

### P2.10 Quality — Sprint 5

| Lifecycle step | What to build |
|---|---|
| **TQA-06** Testing (GPT) | Test submissions, reports, re-tests per buyer rule |
| **TQA-07** Sample sealing | Sealed-sample record before bulk |
| **TQA-08** Inspections | PPM, inline, pre-final, final (third party); booking ≠ pass; result and **inspection certificate upload**; if final is not Passed, Commercial is **warned at booking and ex-factory but not blocked** (decision 18 Nov); R22 alert |
| **PRM-07** Packing list review | Size ratio, UPC, carton size and qty checked against the PO before inspection (#38) |

The mobile inspection app follows in P2.12 (mobile v1).

### P2.11 Commercial & Logistics — Sprints 4–6 (the largest package)

One **Shipment** record runs through the 15 SOP gates. Gates only move forward, each is entered within 24 h of its event, and a reversal needs Manager approval (R39).

| Sprint | Gates | Lifecycle steps | What to build | Rules |
|---|---|---|---|---|
| S4 | 01–05 | **MER-12, COM-03** | Monthly shipment projection from order data (PO date + 50 days, all buyers), by destination/POD, buyer, PO, split deliveries; draft packing list (CTN, CBM) from the order's packs and the packing specification ([09](09-shipping-documents.md)) | R18, R19 |
| S4 | 04 | **COM-04, MGT-04** | **Container costing**: cost per container from CBM (freight, delivery, extra drop ~USD 500), cost per piece vs **average freight reserve of the CBDs in the container**; anything above → HOD then Management; **booking blocked until approved** | R20 |
| S4 | 05 | **COM-05** | Booking with forwarder: vessel, cut-offs, equipment; Excel booking export + e-mail (#45); KPI PO→booking ≤ 3 days | R21 |
| S5 | 06 | **COM-06** | Inspection certificate check, ex-factory, CFS handover; alert on handover-date change | R23 |
| S5 | 07–08 | **COM-07** | **Stuffing-report upload → auto-fill container, seal, vessel, voyage, ETD/ETA, BL no.**; shipment advice; alert if a container misses the planned vessel | R24 |
| S5 | 09 | **COM-08** | Vendor invoice & piece-wise PL upload (#39), checked against SC (**0% price tolerance**, #40); generate buyer **commercial invoice** and **piece-wise or container-wise PL** (buyer-specific); merchant verification; **maker–checker** before release. Design, checks SD-01 to SD-14 and batch handling of up to 1,000 POs: [09](09-shipping-documents.md). Replaces Commercial's browser tool *Walmart PO → Packing List & Invoice* | R28, R29 |
| S5 | 09 | **COM-09** | BL draft (shipper/consignee/notify from SC, vessel from advice, cartons/PO/style from invoice; combined containers: first and second consignee), COO | R27 |
| S5 | 10 | **COM-10, COM-11** | **Inspection Certificate (IC)** to factory (colour, digitally signed PDF); **bank submission tracker**: shipper/negotiating bank, SC, invoice, value, BL, courier tracking numbers both legs, BOE; bank-specific formats (Mashreq, Dhaka Bank, DBS, ICICI); optional buyer-LC record (Arvind, conflict X2) | R30–R32 |
| S6 | 11 | **COM-12** | ISF / AMS status and Excel export for US shipments; **ISF ≥ 24 h before loading, 72 h warning** (penalty USD 5–10k) | R25, R26 |
| S6 | 12–13 | **COM-13** | Vessel tracking (mother vessel, current vs initial ETA); **BL surrender / telex release alert 7 days before ETA**; arrival notice | R33, R34 |
| S6 | 14 | **COM-14** | DDP clearance: customs invoice, DO, trucker sheet per container (UTL, VP Express, ATU) with column selection, port & warehouse appointments (multi-drop), **POD upload**, empty-return within free time | R35, R36 |
| S6 | 15 | **COM-15** | Freight / duty / trucking bills and credit notes vs agreed rates and costing (**±3%**); payment recap; shipment closed and archived | R37, R38 |
| S6 | — | KPIs | On-time shipment ≥ 95%, documentation accuracy ≥ 98%, delivery success ≥ 95%, clearance ≤ 3 days, PO→booking ≤ 3 days | R40 |

**Blocked by:** open point 6 (container-costing format), 9 (Hannan's top sheet of all commercial formats in sequence), 33 (list of DDP buyers), and the bank formats.
**Milestone (8 Mar 2027): Commercial runs only in the ERP and its Excel trackers are retired.**

### P2.12 Design, Product Development, Sampling & Technical — Sprints 7–8

| Stage | Steps | What to build |
|---|---|---|
| F01 | **DES-01, PD-01, PD-02** | Style library with images and range plan per buyer/season; buyer inquiry (inquiry no., hit ratio, lost reason); **AI tech-pack import (Gemini)**: style, colours, sizes, POMs, images, BOM, construction from any buyer format, with a captured-vs-missing self-check and user override; measurement chart on the style |
| F02 | **PD-03, COM-01** | Sampling critical path from buyer-wise templates (woven/knit 77 days, sweater 92, costing 24: R07–R09); HS code / duty / tariff request to Commercial as a task, result on the style; CIS duty format (#44) |
| F03 | **PD-04, PD-05, PD-06, PD-08, PD-09, PD-10, PD-11** | Lab dip / knitdown approvals as T&A activities; sample material booking + mill quotation comparison; **sample requisition / sample PO** (common format, sample types Proto/LR/AFM/LAS/SRS/FIT/PP/size set, mandatory sequence #14); sample status; **internal review** with initial vs actual measurements (#26); **dispatch with AWB**, free-sample challan (#13) or **sample sale invoice** (#12); buyer comments approve/reject with **9th-day follow-up alert** (R15) |
| F03 Technical | **TQA-01…04** | Technical risk assessments; spec package; technical sheet from measurement chart (#27); FIT and PP review with images; PP meeting record; bulk-start check |
| F04 | **PD-07, PD-12, MGT-01** | YY / SMV / wash-cost requests (CAD, Simba IE, washing team) with answers on the costing; **development costing rounds**; buyer formats Walmart LAS, Catalyst CLS, vendor cost form with DDP price; BH → Director review before the price goes to the buyer; 48 h denim rule (R06) |
| F05 / X3 | **PD-13, PD-14** | Buyer selection (selected / pending / rejected) incl. one sample offered to several buyers (#9); handover: **copy development costing into order costing** (#15) |
| Mobile v1 | — | React Native app: approvals inbox, QA inspection with photos (offline), production-update capture |

**Blocked by:** open point 18 (formats owed by PD: sample sale invoice, technical sheet, requisition, YY/SMV/wash request) and 30 (the Design and Production Team sessions of 15 Oct).

### P2.13 Walmart Retail Link — Sprint 8

| Step | What to build |
|---|---|
| **RL-01** | AEX / BQS per country (USA, Mexico, Canada) on the order |
| **RL-02** | Data collection from what the ERP already holds: HS & duty (Commercial), AEX & carton measurements (Production), NSS / fabric / CAD (PD), UPC & colour (RL). **Completeness check: only missing or invalid fields go back to their owner as tasks** |
| **RL-03** | One complete RL file generated, reviewed and approved |
| **RL-04** | Quote reference recorded; "quote ≠ PO" status |
| **RL-05** | Already in P2.3 (PO check) |

**Milestone (5 Apr 2027): all merchandising and PD teams are off Mozart, and Mozart is read-only for Groups 1–2.**

### P2.14 Finance & order closing — Sprints 9–10

| Step | What to build |
|---|---|
| **ACC-01** Sales invoices | Per selling entity (FX, HL, RG, IG, DTL), by contract; numbering per company |
| **ACC-02** Purchase invoices | RMG, raw-material, testing and inspection bills against the contract budget; **0% tolerance vs SC/PO**; differences need approval (second approver: open point 23); bill upload (#47) |
| **ACC-03** Receipts | Per entity and contract; structured due dates from payment terms |
| **ACC-04** Factory & supplier payments | **Back-to-back**: due once the buyer receipt is recorded against the contract; Accounts Manager → Management approval |
| **PRM-09** | Supplier-payment follow-up view for merchants |
| **ACC-05** Chargebacks & debit notes | Linked to contract; optional recovery from factory (later phase per 18 Nov; scheduled here) |
| **ACC-06** Order closing | Reconcile sales, purchase, raw material, testing/inspection, duty, freight, finance, marketing → **contract P&L**; close contract |
| **ACC-07** Tally Prime link | Voucher push per entity (sales, purchase, receipt, payment) with sync log and retry; opening balances from Tally |
| Intercompany | Fortunex USA Corp as both entity and customer |

**Blocked by:** open point 26 (buyer-wise credit days and due-date base), the functional currency and fiscal year per entity (06 §7.16 Q1), and the second bill approver.
**Milestone (1 May 2027): finance leaves Mozart and Tally is fed only by the Fortunex ERP.**

### P2.15 HR, document automation, integrations — Sprints 11–12

- HR for the Dhaka liaison office: employees with controlled lists, attendance, leave, travel/expense; payroll export to finance.
- Document automation: template library per entity / buyer / bank (SC, IC, CI, PL, BL draft, sample invoice), QR-verified PDFs, SharePoint archiving.
- Simba integration (open point 21: Simba gets GMPO/SC like any factory). Send SC out, receive YY/SMV/wash and production status back.
- Buyer PO parsers: Infor Nexus, e-SPS, MBP.
- Factory portal pilot: vendor invoice & PL upload (feeds COM-08).

**Milestone: Mozart read-only for all users.**

### P2.16 AI, analytics, hardening — Sprint 13

> **Changed by [ADR-0002](../adr/0002-ai-native-platform.md) (accepted 2026-12-10):** document automation is no longer deferred to this sprint. Each business module ships with its AI drafts (PO → Sale Order with P2.3, tech pack → style and BOM with the style and BOM work, stuffing report → shipment with Commercial). This sprint keeps the cross-cutting items: the assistant in Teams, T&A risk prediction, and promoting proven document types to autonomy level L3.

- AI assistant: PO PDF → draft Sale Order (MER-02), stuffing report reading (COM-07), T&A risk prediction, Ask-the-ERP, and daily production capture from Teams (TQA-09, which BlueKaktus declined).
- **MGT-05 Management view**: one combined view across entities, covering shipment projection, receivables, delivery and contract margin. Lakehouse + Power BI.
- Load test at 1,000 users, penetration test, DR failover drill, final Mozart archive export into the ERP archive schema.

**Milestone (end June 2027): Mozart decommissioned.**

---

## 5. What to start on Monday 14 December (Sprint 1 backlog, in order)

| # | Ticket | Owner |
|---|---|---|
| 1 | Roles & permission catalogue + `adm.role`, `adm.user_role`, permission checks in DRF | Backend |
| 2 | `core.business_team` (+ members) and `adm.data_scope` with query-layer filtering + tests | Backend |
| 3 | `core.business_calendar` (Dhaka Fri–Sat, HK/UAE Sat–Sun, holidays) | Backend |
| 4 | Approval engine: policies, requests, steps, due/remind/escalate job, inbox API | Backend |
| 5 | Numbering series & counters (GROUP scope for SC) | Backend |
| 6 | Blob storage + attachments + document types | Backend + DevOps |
| 7 | Outbox, Celery worker/beat, Redis; Graph e-mail sender; in-app notifications | Backend + DevOps |
| 8 | Import framework + `core.external_ref` + `mig` schema | Backend |
| 9 | Party, terms, seasons, colours, sizes, HS/duty, factory profile, with APIs | Backend |
| 10 | Web: list page, record page, approval inbox, attachments panel, import wizard | Frontend |
| 11 | Administration screens (users, access, roles, scopes, policies, numbering, calendars) | Frontend |
| 12 | First deployment to Azure dev, then staging; deploy workflow with migrate job | DevOps |
| 13 | Master-data migration dry run; duplicate report to Commercial | Data migration |

### Sprint 1 progress

Delivery order for Sprint 1, one module at a time: (1) Approval Engine → (2) Notification Framework → (3) Attachment & Document Intake → (4) **AI Platform Core** → (5) Numbering System → (6) Role & Data Scope Management. The AI Platform Core was added on 2026-12-10 when AI became a native platform layer ([ADR-0002](../adr/0002-ai-native-platform.md), [08](08-ai-native-architecture.md)); the ERP lead accepted the ADR the same day.

| Module | Status | Covers tickets | Notes |
|---|---|---|---|
| **Approval Engine** | **Done** (2026-12-10) | 3, 4; approval parts of 10 and 11 | `core.business_holiday` calendar, policies with conditions, multi-step requests, maker ≠ checker, Day-N deadlines, reminder and escalation job (R41), SOP seed (11 policies), API, web inbox, record and policies pages. [Developer guide](../modules/approval-engine.md). Role-based approvers and policy editing switch on with module 5; notifications and e-mails came with module 2. |
| **Notification Framework** | **Done** (2026-12-10) | 7 (notification part) | Type registry, in-app inbox (bell, Notifications page), per-user e-mail settings (escalation e-mails mandatory), e-mail outbox sent through Microsoft Graph by a Container Apps job every minute with retries, nightly retention, recipient-only RLS. Approval steps, reminders, escalations and outcomes now notify. No Celery or Redis needed: the in-transaction write plus the outbox job give the same guarantee. The daily "upcoming activities" digest waits for T&A (it has nothing to list yet) and would be the first AI-written notification ([guide §1](../modules/notification-framework.md)). [Developer guide](../modules/notification-framework.md). E-mail goes live once IT grants `Mail.Send` and sets `FX_NOTIFY_MAILBOX` / `FX_WEB_BASE_URL`. |
| **Attachment & Document Intake** | **Done** (2026-12-11) | 6 | Upload Center (drag and drop, progress), shared-mailbox intake through Graph, content-addressed private Blob storage, SHA-256 duplicates and reference-based possible duplicates, versions, file validation (type by content, Office parts, passwords, ZIP bombs), malware scan (Defender for Storage or ClamAV, fail-safe), ZIP / `.eml` / `.msg` unpacking, reading of PDF, Excel, Word, CSV, RTF and images with OCR (Azure AI Document Intelligence), rule-based classification of the 8 document types with reasons, a PostgreSQL processing queue, signed downloads, review notifications, documents list, record and queue pages. `AIProvenanceMixin` added to the shared kernel. [Developer guide](../modules/document-intake.md), DB [§7.18](06-mvp-database-design.md). Mailbox intake goes live once IT grants `Mail.Read` and sets `FX_DOCUMENT_MAILBOXES`. |
| **AI Platform Core** | **Done** (2026-12-13) | — | Document → classify → extract → validate → rules → draft → human review → approval → ERP save, with no automatic commit. `fortunex.docintel` (the Hub's engine) with the Wal-Mart, Catalyst, Falabella, Cencosud and order-sheet readers; Gemini gateway with budget, kill switch and call log; prompt registry; confidence per field; Business Rules Engine with company settings; Document Inbox, draft review and AI automation pages. [Developer guide](../modules/ai-platform-core.md), DB [§7.19](06-mvp-database-design.md). **Not included:** the remaining Hub readers (SPARC, Aeropostale, Lucky, Arvind, cost sheet, tech pack, shipment, vendor invoice …) and the evaluation harness follow one per change. Drafts can be sent for approval once a module registers a save target: Sale Order comes with Merchandising. The model stays off until decision A2 |
| Numbering System | **Next** | 5 | Drafts get no number; it is drawn when a draft is accepted |
| Role & Data Scope Management | **Step 1 of 5 built** (2026-12-13): tables, roles, teams, first administrator | 1, 2; access part of 11 | [Design](../modules/role-and-data-scope.md). Provides the `ApproverDirectory` and the permission checker the approval engine already calls, plus the AI permissions (`ai.review_<doc_type>`, `ai.manage_automation`, …) |
| *Master Data (P2.2, parallel)* | *First part done* (2026-12-11) | 8 (masters part) | Buyers, brands, suppliers, factories, seasons, currencies — see P2.2 above |

---

## 6. Decisions needed, and when

| Needed by | Decision | Package |
|---|---|---|
| 14 Dec | Pilot business team (recommendation: Team Amit, mostly FOB) | P2.7 |
| 14 Dec | Named approvers per team: who is "Management", and who approves new parties | P2.1 |
| 14 Dec | Functional currency and fiscal-year start per entity; is Hopelink in the MVP; Arion / Fortunex USA in scope | P2.2 |
| 14 Dec | BlueKaktus contract: notice period and data-export rights; full export requested | P2.7 |
| 28 Dec | Buyer over/under-shipment tolerance per buyer | P2.5 |
| 28 Dec | SC prefixes for HL, RG, DTL | P2.5 |
| 11 Jan | CMPT material flow written (open point 4) | P2.8 |
| 25 Jan | Container-costing format (open point 6); commercial formats top sheet (9); DDP buyer list (33); bank formats | P2.11 |
| 25 Jan | Wal-Mart shipping documents: who issues the invoice Wal-Mart receives, at which price, and which invoice series ([09 §10](09-shipping-documents.md#10-questions-for-commercial)) | P2.11 |
| 25 Jan | Which buyers really use buyer LCs: the workbook says none, but Arvind evidence shows LCs (discovery X2) | P2.11 |
| 8 Mar | PD formats owed (18); Design & Production session content (30); Arvind / Bimini Bay paths (32) | P2.12 |
| 5 Apr | Buyer-wise credit days (26); second approver on vendor bills (23) | P2.14 |
| 3 May | Simba data-exchange method (21) | P2.15 |

---

## 7. How progress is measured

| Measure | Target |
|---|---|
| Lifecycle steps live in the ERP | 0 → 20 (11 Jan) → 52 (8 Mar) → 69 (5 Apr) → 78 (1 May) |
| Timed rules R01–R41 automated | 12 (11 Jan) → 34 (8 Mar) → 41 (5 Apr) |
| Orders entered in ERP vs Mozart (adoption dashboard) | 100% for each team after its cut-over date |
| Approvals inside SOP deadline | ≥ 95%; the rest escalated by the system, none silently late |
| Commercial KPIs (R40) | Measured from ERP data from 8 Mar |
