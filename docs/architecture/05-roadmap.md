# 6. Roadmaps

**Version:** 2.0 · 2026-12-09 · **Basis:** [ADR-0001 Replace Mozart](../adr/0001-replace-mozart.md), [Business Discovery](../discovery/01-business-discovery.md), [MVP DB design v1.0](06-mvp-database-design.md)

## Guiding principles

1. **Replace Mozart by business team, not big-bang.** A team moves its whole order spine to Fortunex ERP and stops entering those orders in Mozart. No order lives in two systems.
2. **Build the spine first, then extend sideways.** Sale Order → Costing → Sales Contract (M1), then shipment (M2), then upstream sampling and CMPT materials (M3), then money (M4).
3. **Foundations are never cut** (tenancy, approvals, audit, migration traceability), even when features slip.
4. **Every month ends with a cut-over milestone** that removes something from Mozart or Excel.

## Assumed team

| Role | Count | Notes |
|---|---|---|
| Chief Architect / Tech Lead | 1 | owns ADRs, reviews every schema change |
| Backend (Django) | 3 | |
| Frontend (React / MUI) | 2 | |
| Mobile (React Native) | 1 | from month 3 |
| QA / test automation | 1 | |
| DevOps (part-time) | 0.5 | |
| Data migration engineer | 1 | **new, because Mozart is being replaced**; months 1–6 |
| Business Analyst / Product Owner | 1 | from Fortunex (ERP lead); answers process questions within 24 h |
| Key users | 1 per team / function | Merchandising pilot team, Commercial, Accounts, Audit |

AI-assisted development (Claude Code) is assumed to raise throughput, not to replace reviews.

---

## 6.1 30-Day MVP

### Goal

> A pilot business team runs its new orders entirely in Fortunex ERP. It captures the Sale Order (FOB/CMPT, buyer POs, deliveries, packs, colour × size), gets it approved on Day 1, builds and approves the order costing in two steps, has the factory allocation approved, and issues a Management-approved Sales Contract / GMPO with Fortunex SC numbering and Rev n + date. T&A runs with buyer-wise templates. Late approvals escalate automatically. Management sees the contract summary for the whole group from Fortunex ERP instead of the Excel workbook.

### Pilot team (recommendation)

Choose the team whose open orders are **mostly FOB**, because CMPT BOM/RMPO arrives in month 2. The documents suggest **Team Amit** (sweaters: Walmart US/MX, Lucky Brand; the sample SCs are factory-FOB). Confirm with the order data in week 1. A CMPT-heavy team (Rani) joins in month 2.

### In scope

| Area | Included |
|---|---|
| Platform | Entra ID SSO; tenancy for HK/UAE entities + Dhaka location; RBAC with business-team and customer scopes; audit log; numbering (incl. group-wide SC serial); attachments with document types; outbox; in-app + email notifications |
| Approvals | SOP approval engine: policies, Day-1/Day-2 due times on business calendars, reminders, next-day escalation to Management, maker ≠ checker |
| Masters | Party master with short codes, roles, approval and de-duplication; structured payment terms; price terms; seasons; ~600 colours; size groups; HS codes; T&A templates; business teams |
| Merchandising | Style (with tech pack and documents); **Sale Order** with deliveries, buyer POs, channels, packs and breakdown; Excel import of buyer POs (Walmart pack details first); order costing with internal expenses and margin, 2-step approval; Sale Order revisions with Management approval; buyer-wise bulk T&A |
| Sourcing | Factory profile (basic); factory allocation with Management approval; **Sales Contract / GMPO** with lines per delivery, projection SC, Rev n + date, PDF; CBD from costing |
| Reporting | Contract summary (entity / buyer / factory), open approvals, T&A delays, order book; Excel export |
| Migration | Masters (party, terms, colours, sizes, seasons); **all open SCs from the Contract Summary** (read-only history for non-pilot teams); the pilot team's open sale orders and costings from Mozart |
| Ops | CI/CD, dev / staging / prod on Azure, monitoring, backups and a restore drill |

### Out of scope for the MVP

CMPT BOM and RMPO; sampling and development costing; Retail Link file; Commercial & Logistics gates; Quality; Finance; HR; mobile; AI assistant; buyer/factory portals.

### Week by week

| Week | Focus | Deliverables | Exit check |
|---|---|---|---|
| **W1 (Days 1–7)** — Foundations & decisions | Repo, IaC, skeleton | Monorepo + CI; Azure dev/staging; Django skeleton (shared kernel, platform); Entra ID login; tenancy + RLS; audit writer; React shell (Dynamics-style); **answers to the §7.16 questions**; Mozart data-export request sent to BlueKaktus; pilot team confirmed | SSO login with entity switcher; every write audited; export request acknowledged |
| **W2 (Days 8–14)** — Masters, access, approvals | Security & data | Roles, permissions, team/customer scopes; approval engine with escalation job; party master with approval and duplicate check; structured payment terms; colours, sizes, seasons, HS codes; Excel import framework; master data migrated and cleaned (Walmart ×4 → 1…) | Merchant sees only their team; a pending approval escalates the next business day; masters signed off by Commercial |
| **W3 (Days 15–21)** — Order spine | Merchandising + Sourcing | Style; Sale Order with deliveries / packs / breakdown and Walmart pack-details import; order costing with internal expenses (permission-masked) and 2-step approval; factory allocation; Sales Contract with group serial, lines, projection SC, revision flow, PDF; CBD; events wiring | End-to-end: buyer PO → approved Sale Order → approved costing → Management-approved SC PDF `FL-…-26xx Rev 0` |
| **W4 (Days 22–30)** — Reporting, migration, go-live | Close the loop | Contract summary + open approvals + T&A delays on read replica; buyer-wise T&A with alerts; open-SC migration (≈519 active lines) reconciled to the workbook totals (USD 60.1 M / 10.6 M pcs); pilot team's open orders migrated; performance test (300 concurrent users); permission matrix test; UAT with the pilot team; production go-live; Mozart frozen for the pilot team | Migration reconciles to the cent and piece; UAT sign-off by the pilot BH; p95 < 400 ms; no critical/high security findings |

### MVP success criteria

* The pilot team enters **no** new orders in Mozart after go-live.
* 100% of the pilot team's Sale Orders, costings and SCs are approved inside the SOP deadlines, or escalated by the system.
* Management uses the ERP contract summary in place of the Excel workbook.
* Zero cross-team or cross-entity data leaks in permission tests.

### Top MVP risks

| Risk | Mitigation |
|---|---|
| BlueKaktus is slow to export data | Request on Day 1; fallback: export via Mozart screens/Excel and the Contract Summary workbook |
| Teams in two systems confuse Commercial | Daily open-SC reconciliation report across both systems; Commercial keeps its Excel trackers until month 2 |
| Approval SOP has unnamed approvers (Management, party approval) | Decide in W1; the engine is configurable without code |
| Buyer PO formats vary | Start with Walmart pack details + generic Excel template; other parsers follow by priority |
| Scope creep (CMPT, sampling) | Fixed list above; requests go to the month 2–3 backlog |

---

## 6.2 Six-Month Roadmap (Mozart replacement)

| Month | Theme | Scope | Cut-over milestone |
|---|---|---|---|
| **M1** | Order spine (MVP) | As above | **Pilot team off Mozart** for new orders; contract summary from ERP |
| **M2** | CMPT, Commercial & Quality | **CMPT:** BOM from costing (From supplier / From Fortunex, size-wise excess), Audit → BH/MM approval, RMPO to suppliers with PIs and advance TT, CBD/SC revision to actual PI (3 weeks before delivery). **Commercial & Logistics:** shipment projection (PO + 50 days), container costing vs CBD reserve with HOD → Management approval, booking, 15 status gates, stuffing-report upload, vendor invoice/PL → buyer CI and container/piece-wise PL with maker–checker, BL draft, IC, bank submission + courier tracking, buyer LC record, ISF/AMS, DDP clearance, trucker sheet, POD, cost bills ±3%. **Quality:** final inspection (warning gate), tests, inspection certificate upload | **Commercial runs only in ERP** (Excel trackers retired); **2 more teams** (incl. a CMPT team) off Mozart |
| **M3** | Upstream: Design, PD & Sampling; Walmart Retail Link | Buyer inquiry; style library; AI tech-pack import; measurement chart; sampling critical path; sample requisition / sample PO; internal review; AWB dispatch; free-sample challan / sample sale invoice; buyer comments with 9-day follow-up; YY/SMV/wash requests (Simba link v1); development costing rounds + buyer formats (LAS, CLS, vendor cost form); selection & projection; RL data file and quote tracking; daily production entry & weekly status; packing-list review; **mobile app v1** (QA inspection, approvals) | **All merchandising and PD teams off Mozart**; Mozart read-only for Groups 1–2 |
| **M4** | Finance | Contract ledger per entity; AR with structured due dates; factory/supplier bills at 0% tolerance vs SC/RMPO; back-to-back payment release (Accounts Manager → Management); receipts; logistics cost bills; rebates/chargebacks; intercompany; contract P&L and order closing; **Tally Prime voucher push per entity**; group COA mapping; opening balances from Tally | **Finance off Mozart**; Tally fed only by Fortunex ERP; first month closed with contract P&L |
| **M5** | HR, Document automation, integrations | HR for the Dhaka liaison office (employee master with controlled lists, attendance, leave, travel/expense, payroll → finance); template library per entity/buyer/bank, QR-verified documents, SharePoint archiving; Simba integration v2 (GMPO out, production status in); buyer PO parsers (Infor Nexus, e-SPS, MBP); factory portal pilot (vendor invoice & PL upload) | **Mozart switched to read-only for all users**; HR off spreadsheets |
| **M6** | AI, analytics, hardening, decommission | AI assistant (Ask-the-ERP, PO extraction to draft Sale Orders, stuffing-report reading, T&A risk, Teams daily-production capture); lakehouse + Power BI (contract P&L, buyer / factory / team performance); load test at 1,000 users; penetration test; DR failover drill; final Mozart archive export into the ERP archive schema | **Mozart decommissioned**; subscription ended; full go-live sign-off |

### Cross-cutting tracks

| Track | Activities |
|---|---|
| **Mozart exit** | Month 0: check contract, notice period and export rights. M1–M5: team-by-team freeze. M6: final archive export, verify, cancel |
| Data migration | M1: masters + open SCs + pilot orders · M2: commercial history (export recap, bank submission, container tracking) + CMPT open orders · M3: styles, samples, costings · M4: Tally opening balances, open AR/AP · M5: employees · M6: Mozart archive |
| Parallel-run control | Daily reconciliation of open SCs and approvals across Mozart / Excel / ERP until each team is cut over |
| Architecture governance | ADR per significant decision (next: ADR-0002 Tally vs own GL, ADR-0003 Simba integration contract); import-linter boundary checks in CI |
| Security | Threat model per module; quarterly access review; pen test in M6 |
| Training & change | Train-the-trainer per team; super-users in each business team; adoption dashboard (orders entered in ERP vs Mozart) |
| Performance | Load test each release against the 1,000-user profile |

### Phase 2 backlog (after month 6)

* Buyer portal (order status, documents) and full factory portal
* Own general ledger replacing Tally (subject to ADR-0002 and auditors)
* Sustainability and traceability (EU Digital Product Passport readiness)
* EDI / API with Walmart and other major buyers where offered
* Advanced factory allocation recommendations (capacity, performance, cost)

### Governance cadence

| Cadence | Forum |
|---|---|
| Daily | Stand-up; parallel-run reconciliation review (during overlap) |
| Weekly | Demo to key users; backlog grooming with the BA; migration status |
| Bi-weekly | Release to staging; production release after UAT sign-off |
| Monthly | Steering committee: cut-over milestone go/no-go, Mozart exit status, risks, scope |
