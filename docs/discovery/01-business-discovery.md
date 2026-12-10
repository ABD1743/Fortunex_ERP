# Business Discovery — Findings from Fortunex Documentation

**Reviewed:** 2026-12-09 · **Status:** Baseline for architecture revision · **Owner:** Chief Architect

This file records what Fortunex's own documents say about the business, where they disagree with each other, and what that changes in the Fortunex ERP architecture. Personal data (emails, phone numbers, ID numbers, addresses of employees) was read only to understand structure and is **not** reproduced here.

---

## 1. Sources reviewed

| Source | What it is | Depth |
|---|---|---|
| `Fortunex_Business_Rules.xlsx` | 30 discovery questions + 44 configured business-rule keys (Mozart) | Read in full |
| `Fortunex_ORDER_LIFE_CYCLE_Mozart.xlsx` | 78 steps across 8 teams, stage map F01–F21, hand-offs, 41 deadline rules, buyer rules, document chain, 48-point Mozart register, 33 open points | Read in full |
| `Fortunex_Order_River.pdf` | One-page visual of the same life cycle (46 steps, 4 loops) | Read in full |
| `users_roles_and_approvals FINAL.xlsx` | 30 users, role reference, approval screens | Structure + roles |
| `FORTUNEX_Employee Database (Till 30th oct 2026).xlsx` | 146 employees, 30 columns | **Structure and counts only** |
| `party master/*` | Party master with SC party codes; quick-setup masters (seasons, ~600 colours, ~670 size rows, UoM, garment types, categories) | Structure + samples |
| `payment terms.xlsx` | 38 payment-term strings | Read in full |
| `Contract Summary Report_Updated.xlsx`, `SC SL.xlsx` | 3,083 SC lines, entity/buyer/factory pivots; SC serial registers 2023 and 2026 | Pivots + samples |
| `Mozart_Data_Collection_Top_Sheet.xlsx` | 17 sample styles traced through Order No → CBD → SC → Buyer PO | Read in full |
| `Commercial/REPORTS/*`, `Commercial/FORMATS` (list) | Bank submission, container tracking, export recap, freight calculation, HS code & duty, payment recap, SC report, shipment projection, trucker sheet | Headers + samples |
| `Account & Finance/…` | Group entity COA (8 entities), Finance gap analysis of Mozart (30 findings), ERP finance page notes | Read key sheets |
| `Design/`, `Retail Link/` implementation templates | Mozart activity mapping per module | Read key sheets |
| 4 HTML tools in root | Fortunex's own browser tools: PO PDF → size breakdown, pack-details consolidation (Walmart US/Canada), AI → PDF converter | Purpose and logic |
| `Data Collection/`, `Product Development/`, `Production/`, `Technical/`, `Quality/` (≈7,500 files) | Style and order working folders per team | Sampled through the top sheet and coverage chart, not file by file |
| `Meeting Videos/` (7 recordings) | CRP Phase 1 sessions and Nov sessions | **Not reviewed** (video). The lifecycle workbook already summarises them |

---

## 2. Corrections to the architecture's earlier assumptions

| # | Earlier assumption (docs/architecture v1) | What the documents say | Severity |
|---|---|---|---|
| C1 | Fortunex earns **commission** | **Trading model**: Fortunex buys finished garments from factories and **sells** them to buyers. "No commission model." Margin = sale price − factory price − Fortunex's own costs | Critical |
| C2 | Fortunex Ltd is a **Bangladesh** company, base currency BDT, BD VAT/AIT | Fortunex Limited is a **Hong Kong** company. The group has **8 entities** in HK, UAE, USA and Bangladesh (§3). Trading is in **USD**. Bangladesh is a liaison/sourcing office | Critical |
| C3 | Commercial module is **LC-centric** (export LC, transfer, back-to-back) | Decision 18 Nov: "No buyer LCs – all TT / open account". The **Sales Contract (SC) / GMPO** to the factory is the central commercial document. (But see conflict X2: Arvind shipments do show buyer LCs) | High |
| C4 | One order type | Every Sale Order carries an **Order Type: FOB or CMPT**, chosen per order. CMPT adds BOM → audit approval → raw-material POs (RMPO) to suppliers, advance TT to suppliers, and a CBD/SC revision to actual PI 3 weeks before delivery | Critical |
| C5 | Price term = incoterm | Buyer term is **FOB, DDP or LDP**. On DDP orders Fortunex itself handles US customs (ISF/AMS), the broker, truckers, port and warehouse appointments, and proof of delivery | High |
| C6 | Generic "Factory PO" | Two factory-facing documents: **Sales Contract / GMPO** (garment manufacturing PO, one SC can club 20–30 styles, carries Rev no. + date) and, for CMPT, **RMPO** (raw-material PO to suppliers) | High |
| C7 | Generic approval matrix by amount | A **management-approved ERP Entry SOP** with fixed approvers, **no value limits**, Day-1/Day-2 deadlines, and next-day escalation to Management (§6) | High |
| C8 | Quality inspection blocks the commercial invoice | Decision 18 Nov: final inspection **warns, does not block** booking or ex-factory | Medium |
| C9 | ERP owns the general ledger | Decision for Mozart: **Tally Prime stays the book of accounts**; the ERP pushes sales, purchase, receipt and payment entries to Tally per entity. Needs to be decided again for Fortunex ERP (§10) | High |
| C10 | Merchandising teams = departments | Merchandising is organised in **buyer-focused business teams** led by a Business Head / VP (Team Vandana, Amit, Rani, Reema, Saifur, plus Rupa and Arun). They are the main profit and data-scope unit | Medium |
| C11 | Orders are a flat colour × size breakdown | Buyer POs carry **pack structures** (pack blocks with size ratios × total packs), **channels** (initial set / store replenishment / online-ECOM), carton/pack-wise prices and in-store dates (Fortunex's own HTML tools prove this logic) | High |

---

## 3. Group legal entities

From `Fortunex_Group_Entity_COA.xlsx` (Entity_Profiles) and the contract summary.

| Code | Entity | Country | In Mozart? | Role in the business | Functional currency (to confirm) | Financial year (to confirm) |
|---|---|---|---|---|---|---|
| FX | Fortunex Limited | Hong Kong | Yes | Main selling entity (Walmart, Arvind, Lucky, WROGN, Cencosud) | USD | 1 Apr – 31 Mar |
| HL | Hopelink Trading Limited | Hong Kong | Yes | Selling entity (Aeropostale/SPARC, Falabella; mostly Simba-made goods) | USD | Confirm |
| IG | Innovative Global Clothing Trading Co. LLC | UAE (Dubai) | Yes | Selling entity (Catalyst, Bimini Bay, Falabella) | USD (AED account held) | Confirm |
| RG | R Group Limited | Hong Kong | Yes | Selling entity (One Jeanswear Group, Dash, Finery) | USD | Confirm |
| DTL | Dependencia Fabric & Textile Trading Co. LLC | UAE (Dubai) | Yes | Selling entity (fabric/garment trading) | USD | Confirm |
| AR | Arion Inc. | USA | No | Garment trading (US customers) | USD | Usually calendar |
| FUS | Fortunex USA Corp. | USA | No | US sales/merchandising office. Also appears as a **customer** in the party master (inter-company) | USD | Usually calendar |
| LO | Fortunex Limited – BD Liaison Office | Bangladesh | No (location) | Where the ~146 staff work: merchandising, QA, commercial, accounts | BDT | 1 Jul – 30 Jun |
| — | Simba Fashions Ltd | Bangladesh | **Separate Mozart database** | Sister **factory** and sampling unit. Treated as a supplier ("gets GMPO/SC like any other factory") | — | — |

**Order book scale (FY 2026-27 contract summary):** 519 active SC lines, **USD 60.1 M** active SC value, **10.6 M pcs**, 21+ factories. By entity: Fortunex 58%, Hopelink 23%, Innovative 19%, small volumes in Dependencia and R Group.

---

## 4. Organisation

* **~146 employees** (Bangladesh), 108 permanent and 38 on probation. Main departments: Merchandising 77, Quality Assurance ~24, Admin 16, Commercial 6, Accounts & Finance 5, Internal Audit 4, plus Design, Sample & Technical, IT, HR and Compliance.
* **Leadership:** Managing Director and three Directors. Two of them sign off costing and GMPOs as "Management".
* **Business teams** (the "Section" field): Vandana, Rani, Amit, Reema, Saifur, Rupa, Arun. Each is led by a Business Head or VP Merchandising, with production managers, PD managers and merchandisers.
* **Functions:** Commercial & Logistics (head + executives), Accounts & Finance (head), Internal Audit (approves the BOM), Technical, QA (in factories), the Retail Link (RL) team for Walmart, and System Administrators.
* **Data-quality note:** department and section names are entered inconsistently ("Saifur's Team", "Saifur Team", "Saifurs Team"; "Quality Assuarance"). The HR master in the ERP must use controlled lists.

### Buyer → team map (from "Buyer rules")

| Team | Buyers / customers | Product |
|---|---|---|
| Vandana | Walmart USA/Canada, Catalyst Creative Group (Walmart brands: No Boundaries, Wonder Nation…), Swim USA, Propper | Woven, knit |
| Amit | Walmart USA/Mexico sweaters, Lucky Brand sweaters, WROGN sweater, U.S. Polo, ID Supply, Lakeshirts | Sweater |
| Rani | Falabella (CO/CL/PE), Cencosud, Walmart USA | Denim, washed woven |
| Reema (+ Ravi) | Catalyst Brands (Aeropostale, Lucky Brand, Nautica) | Woven, knit |
| Saifur | Topson Downs, Arvind, Bimini Bay, Turtle/WROGN | Woven shirts |
| — | OGG (third-party route): Fortunex only does the DDP delivery | — |

---

## 5. Order life cycle (21 stages)

| Phase | Stages | Key Fortunex documents |
|---|---|---|
| Idea and sample | F01 Brief & style set-up · F02 HS code/duty + critical path · F03 Sample loop (Proto/LR/AFM/LAS/SRS/FIT/PP) | Buyer inquiry, style (AI tech-pack import), sample requisition, AWB dispatch, buyer comments |
| Price and win | F04 Costing rounds · F05 Selection & projection · F06 Walmart Retail Link quote & PO | Internal costing (common format), buyer cost sheets (LAS / CLS / vendor cost form), projection, RL file |
| Enter and approve | F07 Sale Order (Day 1) · F08 Costing, 2-step (Day 1) · F09 CMPT: BOM + RMPO (Day 2) · F10 CBD check, SC/GMPO (Day 2) | Sale Order, order costing (+ internal expense tab), BOM, RMPO, CBD, Sales Contract/GMPO |
| Materials & production | F11 Materials, bulk approvals, FIT/PP · F12 Production follow-up, CBD/SC revision | Production & QC file, daily production entry, revised CBD/SC |
| Check and book | F13 Testing, packing list, inspection · F14 Shipment projection, container costing, booking | Inspection certificate, shipment projection, container costing, booking |
| Ship | F15 Handover, stuffing, vessel · F16 Shipping documents · F17 Bank documents · F18 ISF/AMS, tracking, BL surrender · F19 DDP clearance & POD | Commercial invoice, piece-wise / container-wise packing lists, BL draft, COO, IC, bank submission, ISF, POD |
| After delivery | F20 Shipment closure (bills ±3%) · F21 Accounts & order closing (contract P&L) | Payment recap, sales/purchase entries per entity, order closing report |
| Cross-cutting | X1 Revisions (Management re-approves) · X2 Daily tracking & alerts · X3 Samples for several buyers / sample sale | Revision history, T&A alerts, free-sample challan, sample sale invoice |

**Four loops back:** sample rejected (8→4), costing rejected (18→17), final inspection failed (31→28), container cost above reserve rejected (35→34).

### Commercial status gates (SOP FX-COM-SOP-001) — forward only, entered within 24 h, reversal needs Manager approval
01 Draft · 02 CBD received · 03 PO confirmed · 04 Costing approved · 05 Booking confirmed · 06 Cargo collected · 07 Stuffing completed · 08 Sailed · 09 Documents ready · 10 Bank submitted · 11 ISF/AMS completed · 12 In transit · 13 Arrived · 14 Delivered · 15 Closed

### Commercial KPIs
On-time shipment ≥ 95% · documentation accuracy ≥ 98% · delivery success ≥ 95% · clearance ≤ 3 days · PO → booking ≤ 3 days.

---

## 6. Approval matrix (management-approved ERP Entry SOP)

| Document | Entered by | Approval 1 | Approval 2 | Deadline | Applies to |
|---|---|---|---|---|---|
| Development costing (to buyer) | PD / Merchant | Business Head | Director | Before buyer submission | All |
| Sale Order | Data Entry / Merchant | BH / MM | — | Day 1 | All |
| Order costing | Merchant | BH / MM | Management | Day 1 | All |
| BOM | Data Entry / Merchant | **Internal Audit** | BH / MM | Day 2 | CMPT only |
| RMPO (supplier PO) | Merchant | BH / MM | — | Day 2 | CMPT only |
| Sales Contract / GMPO | Commercial | Management | — | Day 2 | All |
| Buyer PO / SC / GMPO revision | Merchant / Commercial | Management | — | On receipt | All |
| Container costing above average CBD freight reserve | Commercial | HOD | Management | Before booking (booking blocked) | All |
| Commercial invoice & document set | Commercial (maker) | Second officer (checker) | — | Gate 09 | All |
| Invoice & packing list | Commercial | Merchant verifies | — | +1 day | All |
| Factory / supplier payment | Accounts Manager (check) | Management | — | Released **after the buyer pays** (back-to-back) | All |
| Vendor bill | Accounts Executive | *Second approver not decided* | — | — | All; **0% price tolerance vs SC/PO** |

Rules: **no value limits**. A pending approval reminds the approver and escalates to Management the next day. Entry and approval by the same user is not allowed.

---

## 7. Timed rules the ERP must enforce (selection; 41 in total)

| Rule | Deadline | Alert |
|---|---|---|
| Sampling critical path | Woven/knit 77 days, sweater 92 days, from tech-pack date | Delay to manager |
| Costing to buyer (denim) | 48 h from inquiry | — |
| Bulk lead time | Woven 90, knit 75, denim 100, sweater 120, repeat 45 days. **Templates are buyer-wise** (decision 18 Nov) | Delay alert |
| FIT comments follow-up | 9th day after FIT dispatch | Reminder |
| CBD/SC revision to actual PI | 3 weeks before delivery (all CMPT) | Merchant + senior management |
| Shipment projection | PO date + 50 days, before month end | — |
| Draft PL → container costing → booking | +2 days each; PO → booking ≤ 3 days | Booking blocked until costing approved |
| Inspection report | Booking + 10 days | Warn if not passed |
| ISF | ≥ 24 h before loading at origin; 72 h warning | Regulatory, USD 5–10k penalty |
| Invoice & PL | Sailing + 2 days; merchant verifies +1 | — |
| Bank-to-bank dispatch / BOE | IC + 3 days / dispatch + 7 days | — |
| BL surrender, arrival notice | 7 days before ETA | — |
| Cost invoices verified | POD + 7, then +5 days, ±3% vs approved costing | Over-charge alert |

---

## 8. Buyer-specific requirements that shape the data model

* **Walmart (US / Canada / Mexico):** quote and PO through **Retail Link** (AEX/BQS per country, RL data file assembled from several teams), Bamboo Rose for specs/FIT/PP, **pack details** (initial set, store replenishment, online), **consolidation formats** (WMUS store/replenishment, WMUS e-com, WMCA master summary), port split, pallet Ti-Hi and CBM calculators.
* **Catalyst Creative Group:** the customer of record for Walmart's own brands. Uses CLS costing sheets, MBP order files, FlexPLM, and DDP delivery to US warehouses (multi-drop).
* **Aeropostale / SPARC:** Infor Nexus POs (retail + e-com), parsed by Fortunex's own PO-to-size-breakdown tool.
* **Falabella / Cencosud:** price confirmed in meetings, costing within 48 h, mill quotes from China/Pakistan/India, CMPT common.
* **Arvind (India):** bulk sampling BOM, sample PO, material sheet by FG code, SC with two bank addresses, **buyer LCs** (State Bank of India, IndusInd).
* **Season codes** are buyer calendars (S1-26, C3A-25, HO25, FYE 2028…). They cannot be a simple year + SS/AW.

---

## 9. Numbering conventions found in use

| Document | Pattern example | Meaning |
|---|---|---|
| Master SC / CBD | `FL-AERO-SIM-2625`, `IG-CAT-GRGL-2601`, `FL-WAL-SSL-26110` | `{entity prefix FL/IG}-{buyer code}-{factory code}-{YY}{serial}`. Serial runs per year across the group (SC SL register 2601…) |
| ERP SC (per line/PO) | `PPO/25-26/84` | Purchase/production order per fiscal year |
| Mozart order | `ORD/4/5/27/138` | Vendor-generated |
| Costing | `COST/FXL/250626/1` | Vendor-generated |
| Commercial invoice | `CI/26-27/0001`, factory invoice `RAL/FOR/96/2026` | Per fiscal year |
| SC revision | `FL-OJG-AKH-2304(REV-1)` | Revision suffix; banks reject an SC without Rev no. + date |

Party codes are short mnemonics used **inside** SC numbers (WAL, WMCA, WMMX, AERO, CAT, FB, CEN, ARD, TD, TTL, WR, LUK; factories SIM, AKH, GRGL, SSL, MZM…). They must stay stable for 20 years.

---

## 10. The Mozart (BlueKaktus) situation

* Fortunex is **implementing BlueKaktus Mozart**. The previous system was BlueKaktus Manufacturing. Go-lives were planned for Group 1 (Design, PD, Merchandising) on **1 Dec 2026**, Group 2 (Production, Commercial) on **7 Dec 2026**, and Group 3 (Commercial docs, Finance/bills) on **14 Dec 2026**.
* The 48-point requirement register is mostly "Configuration/Development". Many Commercial needs are **not in the register**: container costing, BL draft, IC, ISF/AMS, bank submission, trucker tracker, POD, stuffing-report upload, SC revision numbering. Daily production capture from Teams was declared **out of scope** by the vendor.
* The **Finance gap analysis (28 Nov)** lists 30 open findings, 4 of them critical:
  - no opening balances
  - no voucher types
  - no fiscal years or period lock
  - INR/USD base-currency confusion (an invoice converted at rate 90)

  It also found Indian GST/TDS templates in a HK/UAE/US/BD group, two parallel COA trees, AR not agreeing with the GL, a party master with duplicates (Walmart ×4, YKK ×3…), and intercompany not configured.
* **Quality** is covered only as document upload (#32). Inspection results, a pass/fail gate, testing and sealing are not covered. The QA mobile app is a paid add-on later.

---

## 11. Conflicts between documents (need a decision)

| # | Conflict | Sources | Proposed handling |
|---|---|---|---|
| X1 | Business Rules list 4 selling entities (Fortunex, Innovative, R Group, Dependencia). The contract summary and ERP show **Hopelink** as the 2nd largest | Business Rules Q1 vs Contract Summary, Finance notes | Treat Hopelink as a selling entity; confirm |
| X2 | "No buyer LCs – all TT / open account" vs **Arvind shipments under buyer LCs** (SBI, IndusInd) in Bank Submission | Open point 14 vs BANK SUBMISSION.xlsx | Keep an optional *Buyer LC* record linked to SC/invoice; confirm which buyers |
| X3 | Payment terms master has 38 free-text strings with mixed bases (BL, ROG, delivery, DA, advance %) | payment terms.xlsx | Model a structured term: type (TT / LC / DA / Open account), % advance, days, **base event** (invoice / BL / ROG / delivery / documents) |
| X4 | SC price vs ERP costing differ for the same style (e.g. SC $5.50 vs costing $8.93) | Data Collection Top Sheet | Expected: the SC carries the **factory** price and the costing the **sale** price. The ERP must show both and the margin explicitly |
| X5 | Customer duplicates: "Catalyst Brand" vs "Catalyst Creative Group"; Walmart ×4 | Finance notes, party master | Party master needs an approval + de-duplication step (business rule `party_default_active = false`) |
| X6 | Simba data exchange (YY, SMV, wash cost, GMPO) is undefined because Simba runs a separate database | Open point 21 | An integration contract (API or file) between Fortunex ERP and Simba |
| X7 | Functional currency and financial year per entity are unconfirmed | Group COA README | Required before any finance design |
| X8 | Tally Prime stays the book of accounts (Mozart decision) vs the ERP's own GL | Open point 24 | Strategic decision. See the questions below |

---

## 12. What this changes in Fortunex ERP (summary)

1. **Trading P&L per contract replaces commission.** Each Sales Contract line carries the sale price (buyer) and the factory price (SC) with the CBD reserves: freight, duty, finance, commercial. Contract P&L is the key management number.
2. **Multi-entity across HK / UAE / US / BD**, USD functional currency, per-entity fiscal years and numbering. The Bangladesh liaison office is a branch/location. Simba is a supplier party with an integration link.
3. **Merchandising core = Sale Order (FOB/CMPT, FOB/DDP/LDP)** with packs, channels, deliveries and in-store dates. Order costing has an internal expense tab. CMPT adds BOM → RMPO.
4. **Sourcing core = Sales Contract / GMPO** (multi-style, revisioned "Rev n + date", party codes in the number), plus factory allocation approved by Management.
5. **Commercial = shipment-centric:** 15 status gates, shipment projection, container costing against the CBD freight reserve, booking, stuffing, documents with maker–checker, bank submission and courier tracking, ISF/AMS, DDP clearance, truckers, POD, cost-bill closure at ±3%. Optional buyer-LC record.
6. **Approvals engine** implementing the SOP matrix: fixed approver roles per document, Day-1/Day-2 SLA, next-day escalation, SoD.
7. **T&A**: buyer-wise templates for sampling and bulk, with the 41 timed rules as alert definitions.
8. **Quality**: inspection results as a warning gate (not a block), tests, sealed samples, IC.
9. **Finance**: decide between "ERP sub-ledgers + push to Tally" and "full ERP GL". Either way: contract-level sales/purchase, back-to-back payment release, rebates/chargebacks as contra-revenue, intercompany (e.g. Fortunex USA Corp as a customer).
10. **Master data discipline from day one**: approved party master with stable short codes, structured payment terms, buyer-calendar seasons, about 600 colours and 670 size rows to import.

These changes are applied to `docs/architecture/*` in the revision dated 2026-12-09.

**Decision (2026-12-09):** Fortunex ERP **replaces Mozart**. See [ADR-0001](../adr/0001-replace-mozart.md), the [roadmap v2.0](../architecture/05-roadmap.md) and the [MVP database design v1.0](../architecture/06-mvp-database-design.md).
