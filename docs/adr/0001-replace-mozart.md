# ADR-0001: Fortunex ERP replaces BlueKaktus Mozart

**Status:** Accepted · **Date:** 2026-12-09 · **Decided by:** Fortunex management (via the ERP lead) · **Recorded by:** Chief Architect

## Context

Fortunex is going live on BlueKaktus Mozart in three groups: 1 Dec 2026 (Design, PD, Merchandising), 7 Dec (Production, Commercial) and 14 Dec (Commercial docs, Finance). The business discovery ([docs/discovery/01-business-discovery.md](../discovery/01-business-discovery.md)) found:

* Mozart is a manufacturer/Indian-market product configured for a buying house. Indian GST/TDS/IFSC/Schedule III templates are in use for a HK/UAE/US/BD group. An invoice was converted at INR rate 90.
* The finance gap analysis lists **30 open findings, 4 critical**: no opening balances, no voucher types, no fiscal years or period lock, base-currency errors.
* Most Commercial requirements are **outside** the 48-point register: container costing, BL draft, IC, ISF/AMS, bank submission, trucker, POD, SC revision numbering. Quality covers document upload only. Daily production capture was declared out of scope.
* Fortunex's own differentiators (trading contract P&L, CBD reserves, 15 shipment gates, DDP logistics, buyer-specific PO structures) need a system built around them.

## Decision

Fortunex ERP is built as the **single operational system of record** and **replaces Mozart**. Mozart is used only as the **interim system** until each business area is cut over, then made read-only and decommissioned.

## Consequences

1. **Cut-over by business team, not big-bang.** A pilot team moves its whole order spine first. Other teams follow once their scope is live. A team never enters the same order in both systems.
2. **Data migration is a first-class work stream.** Sources: Mozart exports (styles, sale orders, costings, SCs), the Contract Summary workbook (3,083 SC lines, the group's open order book), party/colour/size masters, BK Manufacturing history if needed, and Tally balances. Every migrated record keeps its source reference (`core.external_ref`).
3. **Mozart contract.** BlueKaktus subscription, notice period and data-export rights must be checked by management **now**. Getting a full data export (with documents) is the critical dependency.
4. **The MVP must cover the order spine Mozart was handling for Merchandising** (Sale Order → order costing → Sales Contract/GMPO), not a generic order tracker.
5. **Accounting:** Tally Prime stays the book of accounts until Fortunex ERP Finance (month 4) is live and audited. The ERP pushes vouchers to Tally per entity in the meantime. Whether to retire Tally is a separate ADR after month 6.
6. **Risk:** two systems running in parallel for up to 6 months. Mitigation: per-team cut-over, a daily reconciliation report of open SCs between Mozart and Fortunex ERP during the overlap, and a frozen Mozart scope (no new Mozart customisation spend).
