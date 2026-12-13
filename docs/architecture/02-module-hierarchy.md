# 2. Module Hierarchy

Code prefix in brackets = PostgreSQL schema and permission namespace.
Revised 2026-12-09 to match Fortunex's documented processes ([Business Discovery](../discovery/01-business-discovery.md)). Step IDs (PD-04, COM-08 …) refer to `Fortunex_ORDER_LIFE_CYCLE_Mozart.xlsx`.

## 2.1 Hierarchy

```
Fortunex ERP
│
├── 0. Platform / Core  [core]  (shared kernel — every module depends on it)
│   ├── Tenancy: Group, Company (legal entity: FX, HL, RG, IG, DTL, AR, FUS), Location
│   │   (HK, Dubai, Dhaka liaison, US offices), Business Team (Vandana, Amit, Rani…), Fiscal Year/Period
│   ├── Reference data: Country, Port (UN/LOCODE), Currency, Exchange Rate, UoM & conversions,
│   │   structured Payment Terms (type · advance % · days · base event), Price Terms (FOB / DDP / LDP),
│   │   Ship Mode, Bank & Branch (SWIFT), Buyer-calendar Season, Product Category, Garment Type,
│   │   Colour library (~600), Size groups (~670 rows), HS codes with duty/tariff by destination
│   ├── Party master: Party (one table, stable short code used in SC numbers) with roles →
│   │   Customer, Brand, End customer (e.g. Walmart behind Catalyst), Factory, Fabric/Trims supplier,
│   │   Forwarder, Customs broker, Trucker, CFS, Bank, Test lab, Inspection agency;
│   │   approval before activation; de-duplication
│   ├── Item master: Fabric, Yarn, Trims, Accessories, Packing (garments-specific attributes)
│   ├── Numbering series (per entity, per FY, with Fortunex patterns e.g. FL-{BUYER}-{FACTORY}-{YY}{SEQ})
│   ├── Attachments with document types (internal tech pack, quality report, technical…)
│   ├── Approval engine (SOP matrix, Day-N SLA, next-day escalation, SoD) · Notifications · Outbox
│   └── Audit log
│
├── 1. Administration  [adm]
│   ├── Users (Entra ID), roles, permissions, data scopes (entity, location, business team, buyer)
│   ├── Delegations (approver on leave), business-rule settings (feature flags per entity)
│   ├── Integration settings (Graph, Gemini, Tally, Simba)
│   ├── Import/Export centre (Excel templates for masters, buyer POs, measurement charts)
│   └── Audit & security console
│
├── 2. Design & Product Development  [pd]      (stages F01–F05)
│   ├── Trend research & range plan, style library with images (DES-01)
│   ├── Buyer inquiry: inquiry no., buyer, season, category, sample types needed, hit ratio, lost reason (PD-01)
│   ├── Style: AI tech-pack import (PDF/Excel/.ai), measurement chart (POMs), BOM draft, document types (PD-02)
│   ├── HS code / duty / tariff per style & destination (from Commercial, COM-01)
│   ├── Sampling critical path (buyer-wise T&A: 77 / 92 days) (PD-03)
│   ├── Lab dip / knitdown / CSI colour, yarn confirmation (PD-04)
│   ├── Sample material booking & mill quotations (mostly FOC) (PD-05)
│   ├── Sample requisition / sample PO to factory or Simba sampling unit
│   │   (Proto, LR, AFM, LAS, SRS, FIT, size set, PP; mandatory sequence) (PD-06, PD-08)
│   ├── Internal review: initial vs actual measurement, technical risk assessment (PD-09, TQA-01/02)
│   ├── Sample dispatch with AWB; free-sample challan or sample sale invoice (PD-10)
│   ├── Buyer comments: approve / revise / drop, 9-day follow-up (PD-11)
│   ├── YY (CAD), SMV (Simba IE), wash-cost requests (PD-07)
│   ├── Development costing rounds + buyer cost sheets (LAS, CLS, vendor cost form) (PD-12, MGT-01)
│   └── Buyer selection (one sample, several buyers) & projection; handover to production merchant (PD-13/14)
│
├── 3. Merchandising  [mer]   ← core business spine (F05–F12)
│   ├── Projection (not a PO) and projected Sales Contract mapping with balance qty (MER-01, #35)
│   ├── Walmart Retail Link: AEX/BQS, RL data file assembled from all teams, quote ref, PO check (RL-01…05)
│   ├── Sale Order (Buyer PO): order type FOB/CMPT, price term FOB/DDP/LDP, buyer PO no(s),
│   │   deliveries with in-store / handover dates, channels (initial set / store repl / e-com),
│   │   pack structure (ratio × packs), carton/pack-wise price, colour × size × destination breakdown,
│   │   PDF/Excel PO import (MER-02/03)
│   ├── Order costing: copied from development costing; fabric, trims, CM/CMPT, wash, testing;
│   │   **internal expense tab** (freight, duty, finance, commercial reserves — never printed for factories);
│   │   2-step approval (MER-04/05, MGT-02)
│   ├── CMPT only: BOM from costing (From supplier / From Fortunex, size-wise excess),
│   │   Audit → BH/MM approval; RMPO to suppliers; supplier PIs; advance TT (MER-06…08, AUD-01)
│   ├── CBD (cost breakdown) handover to Commercial (MER-09)
│   ├── Revisions: buyer PO revision → revised Sale Order version, Management approval (MER-11)
│   ├── Buyer-wise bulk T&A (critical path), upcoming-activity mail, delay reasons & escalation
│   ├── Approvals tracker: bulk materials, FIT, PP, PP meeting, sealed sample (TQA-03…05, TQA-07)
│   ├── Production follow-up: production & QC file handover, factory/laundry plan,
│   │   daily production by process (cut/sew/wash/finish/pack) with rejects, WIP (PRM-01…05)
│   ├── CBD / SC revision to actual PI, 3 weeks before delivery on CMPT orders (PRM-06)
│   ├── Packing specification per style × factory × size: piece weight, carton tare, carton size (doc 09)
│   ├── Packing-list review vs PO: size ratio, UPC, cartons (PRM-07)
│   └── PO / shipment tracker, buyer-wise weekly production status (PRM-08, #30, #31)
│
├── 4. Sourcing  [src]   (factory side)
│   ├── Factory profile: capability, capacity, certifications, compliance audits & CAPs, risk rating
│   ├── Factory allocation per order (Team Leader proposes, Management approves) (PRM-02)
│   ├── **Sales Contract / GMPO** to factory: multi-style (20–30 styles), factory price per line,
│   │   CBD reserves checked, Rev no. + date on every revision, two bank addresses where needed,
│   │   Management approval, SC for projection orders (COM-02, MGT-03)
│   ├── Material suppliers & mill quotation comparison (sample and CMPT bulk)
│   ├── Simba link: GMPO/SC out; YY/SMV/wash cost and production status in
│   └── Supplier scorecard: on-time, quality, compliance, price
│
├── 5. Quality  [qa]
│   ├── Standards: AQL tables, defect library, buyer quality manuals
│   ├── Testing (GPT) submissions, third-party lab results, re-tests (TQA-06)
│   ├── Inspections: PPM, inline, pre-final, final (third party), re-inspection (TQA-08)
│   ├── Final-inspection result as a **warning gate** for booking / ex-factory (decision 18 Nov)
│   ├── Mobile inspection app (offline, photos, measurements)
│   └── Claims / CAPA
│
├── 6. Commercial & Logistics  [com]   (F14–F20, SOP FX-COM-SOP-001)
│   ├── Shipment status gates 01–15 (forward only, within 24 h, reversal by Manager)
│   ├── Monthly shipment projection (PO + 50 days) & draft packing list (MER-12, COM-03)
│   ├── Container costing vs average CBD freight reserve; HOD → Management approval;
│   │   booking blocked until approved (COM-04, MGT-04)
│   ├── Forwarder booking (Excel/email), cut-offs, CFS handover, stuffing report upload
│   │   → auto-fill container, seal, vessel, ETD/ETA, BL no. (COM-05…07)
│   ├── Documents: vendor invoice & PL upload → buyer commercial invoice, piece-wise and container-wise PL,
│   │   BL draft, COO, GSP/REX; price/qty check vs SC; maker–checker; merchant verification (COM-08/09);
│   │   factory set at SC price and buyer set at sale price, built from the order's packs (doc 09)
│   ├── Inspection Certificate (IC) to factory; bank-to-bank dispatch, courier tracking, BOE;
│   │   bank-specific formats (Mashreq, Dhaka Bank, DBS, ICICI…) (COM-10/11)
│   ├── Buyer LC record (optional, e.g. Arvind) linked to SC / invoice
│   ├── US import: ISF (≥ 24 h before loading) / AMS, vessel tracking, BL surrender / telex release (COM-12/13)
│   ├── DDP: customs clearance invoice, delivery order, trucker sheet, port & warehouse appointments,
│   │   multi-drop, POD upload, empty-container return (COM-14)
│   ├── Cost bills: freight / duty / trucking / delivery vs agreed rates and costing (±3%), credit notes,
│   │   payment recap, shipment closure (COM-15)
│   └── KPIs: on-time shipment, documentation accuracy, delivery success, clearance days
│
├── 7. Finance  [fin]
│   ├── Contract ledger: sales and purchase per selling entity and SC (ACC-01/02)
│   ├── AR: buyer invoices, structured due dates (BL / ROG / delivery base), receipts, ageing
│   ├── AP: factory invoices (0% tolerance vs SC/GMPO), supplier & cost bills, advances (CMPT TT)
│   ├── Payment release: factory/supplier payment after buyer receipt (back-to-back),
│   │   Accounts Manager → Management (ACC-04)
│   ├── Rebates (Walmart, SPARC…), chargebacks & debit notes as contra-revenue (ACC-05, later phase)
│   ├── Order closing & **contract P&L** (sales − factory − raw material − testing − duty − freight − finance)
│   ├── Intercompany (e.g. Fortunex USA Corp as customer), multi-currency (USD, HKD, AED, BDT, EUR)
│   ├── Accounting-system strategy (decision pending): sub-ledgers + push to **Tally Prime** per entity,
│   │   or full GL (group COA per entity, HK / UAE / US / BD statutory)
│   └── Liaison office expenses (BDT), budgets, fixed assets
│
├── 8. HR  [hr]   (Bangladesh liaison office first)
│   ├── Organisation: departments, business teams, designations, reporting lines (controlled lists)
│   ├── Employee master (146 staff), probation & review due dates, documents
│   ├── Attendance, leave, factory-visit / travel requests, expense claims
│   ├── Payroll (BD tax, PF, gratuity, festival bonus) → finance posting
│   └── Performance (merchandiser KPIs linked to orders and T&A)
│
├── 9. Reporting  [rpt]
│   ├── Contract summary (entity / buyer / factory: SC value, shipped, open, fulfilment %)
│   ├── Order book, shipment projection, PO/shipment tracker, T&A delays, weekly production status
│   ├── Container tracking, export recap, bank submission status, payment recap
│   ├── Contract P&L, buyer and factory performance, business-team profitability
│   └── Power BI semantic models
│
├── 10. AI Assistant  [ai]   → now the AI platform layer used by every module; see 08-ai-native-architecture.md
│   ├── Tech-pack import (style, colours, sizes, POMs, BOM, construction)
│   ├── Buyer PO extraction (Walmart pack details, Infor Nexus, e-SPS, MBP) → draft Sale Order
│   ├── Stuffing report / vendor invoice / PL extraction → commercial documents
│   ├── Ask-the-ERP, T&A risk prediction, daily production capture from Teams
│   └── Usage, cost & prompt audit
│
└── 11. Document Automation  [doc]
    ├── Templates per entity / buyer / bank (SC, GMPO, RMPO, CBD, CI, PL, BL draft, IC, booking, trucker sheet,
    │   sample requisition, challan, buyer cost sheets)
    ├── Immutable generated-document register with Rev no. and QR verification
    └── Distribution via Graph (email, SharePoint per buyer/order, Teams)
```

## 2.2 Dependency rules

```
                    ┌──────────────┐
                    │  core / adm  │  ◄── everyone depends on this
                    └──────┬───────┘
      ┌──────────┬─────────┼──────────┬───────────┐
      ▼          ▼         ▼          ▼           ▼
     hr         pd ◄────  mer ◄──── src         qa        doc / ai (consume all via
                           ▲          ▲           │        public read APIs + events)
                           │          │           │
                           └───── com ┴───────────┘
                                  │
                                  ▼
                                 fin  ◄── hr (payroll), src (factory invoices), mer (RMPO bills)
                                  │
                                  ▼
                                 rpt (read-only over all)
```

* Arrows = "calls public application API of / references IDs of".
* **No cycles.** `mer` learns about inspections, shipments and payments only through **events**.
* Finance never contains other modules' business logic. It receives posting events and applies posting rules.

## 2.3 Key cross-module events

| Event | Producer | Consumers |
|---|---|---|
| `pd.StyleSelected` / `pd.CostingHandedOver` | PD | Merchandising (copy development costing) |
| `mer.SaleOrderApproved` | Merchandising | Commercial (expect SC), Reporting, AI index |
| `mer.OrderCostingApproved` | Merchandising | Sourcing (SC/GMPO draft), Merchandising (BOM if CMPT) |
| `mer.BomApproved` / `mer.RmpoApproved` | Merchandising | Finance (advance TT commitment), Doc (RMPO PDF) |
| `src.SalesContractApproved` / `src.SalesContractRevised` | Sourcing | Merchandising (T&A, handover), Doc (SC PDF Rev n), Finance (purchase commitment) |
| `mer.TAMilestoneDelayed` | Merchandising | Notifications (escalation), AI risk model |
| `qa.FinalInspectionPassed` / `Failed` | Quality | Commercial (warning gate), Merchandising (T&A) |
| `com.ContainerCostingApproved` | Commercial | Commercial booking (unblock) |
| `com.ShipmentGateChanged` (01…15) | Commercial | Merchandising tracker, Reporting, buyer notification |
| `com.DocumentsReady` (gate 09) | Commercial | Finance (AR invoice), Doc (CI/PL/BL draft) |
| `com.ShipmentClosed` (gate 15) | Commercial | Finance (cost bills final, contract P&L) |
| `fin.BuyerReceiptRecorded` | Finance | Finance (release factory payment), Commercial |
| `hr.PayrollApproved` | HR | Finance |

## 2.4 State machines (central)

**Sale Order:** `Draft → Submitted → Approved (BH/MM) → In Work → Partially Shipped → Shipped → Closed` · `Approved → Revising → Approved (Management)` · `On Hold` / `Cancelled` with reason.

**Order Costing:** `Draft → Submitted → Approved L1 (BH/MM) → Approved (Management)`; rejection returns to Draft (loop B).

**Sales Contract / GMPO:** `Draft → Submitted → Approved (Management) → Issued → In Production → Completed → Closed`; revision creates `Rev n` with date, Management approval, previous revision frozen.

**Shipment:** gates 01 → 15, forward only; going back needs Commercial Manager approval with a reason.

## 2.5 Role catalogue (from Fortunex's role and SOP documents)

| Role | Main modules / approvals |
|---|---|
| Managing Director / Director ("Management") | All read; costing 2nd approval, SC/GMPO, revisions, container costing, payments |
| Business Head / VP Merchandising (BH) · Merchandising Manager (MM) | Business team data scope; Sale Order, costing L1, BOM L2, RMPO approvals |
| Merchant / Senior Merchant / Data Entry | Sale Order, costing, BOM, RMPO entry, T&A, production follow-up |
| PD Manager / Sr. Manager Product Development | Inquiry, style, sampling, development costing |
| Production Manager / Sr. Manager Production | Factory follow-up, daily production, packing list |
| Technical | Measurement, FIT/PP, risk assessments |
| QA (in factory) | Inspections, tests, daily production updates |
| Retail Link team | Walmart RL file and quotes |
| Internal Audit | BOM 1st approval |
| Head / Executive Logistics & Commercial | SC/GMPO entry, shipment gates, documents (maker / checker), bank submission |
| Head / Manager / Executive Accounts & Finance | Bills, receipts, payment check, contract closing |
| HR / Admin | HR module |
| System Administrator | Administration |
| Factory / supplier portal user (later) | Vendor invoice & PL upload (#37), SC acknowledgement |
