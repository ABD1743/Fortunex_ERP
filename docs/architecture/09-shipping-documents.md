# 10. Shipping Documents — buyer PO to packing list and commercial invoice

**Version:** 1.0 · 2026-12-13 · **Status:** design, for review by Commercial · **Lifecycle steps:** MER-12, COM-03, PRM-07, COM-07, COM-08 (gate 09), rules R28 and R29
**Source:** Fortunex's browser tool *Walmart PO (RTF) → Packing List & Commercial Invoice*, `PO_to_PackingList_Invoice.html` v1.6 (11 Dec 2026), read in full
**Builds on:** [roadmap P2.11](07-phase2-roadmap.md#p211-commercial--logistics--sprints-46-the-largest-package), [database architecture §4.4](03-database-architecture.md#44-commercial--logistics), [AI-native architecture](08-ai-native-architecture.md)

The tool shows how Commercial prepares shipping documents today. This document records what it does, what the ERP takes from it, what the ERP must do differently, and where each part is built. Nothing here is implemented yet.

---

## 1. What the tool does today

| Step | What happens |
|---|---|
| 1. Upload | Up to 1,000 Wal-Mart PO `.rtf` files, or whole shipment folders. Factory packing-list / invoice workbooks and the forwarder's booking workbook in the same folders are recognised by content |
| 2. PO list and check | Σ cartons and Σ (cartons × pieces per carton) are compared with the PO's own header totals. A mismatch is marked CHECK |
| 3. Style master | Per style and size: net weight per piece, tare per carton, carton L × W × H. Per style: factory price, HS code, description, composition. Colour code → printed name |
| 4. Invoice settings | Parties, banks, S/C and buyer-contract references, terms, invoice series, price basis |
| 5. Preview and export | Packing list and commercial invoice per PO (screen, PDF, one Excel per PO in the factory's format), a CSV, and one "ERP upload" workbook for all POs |

Everything runs in one browser. Settings and the style master are kept in that browser's local storage. Loaded POs, and edits such as EXP numbers, are lost when the page closes.

## 2. Rules the ERP takes over

| # | Rule | Detail |
|---|---|---|
| 1 | **Packs drive the packing list** | One packing-list line per PO pack: solid (one size) or assorted (ratio). Pieces = cartons × pieces per carton |
| 2 | **Carton numbering** | Continuous per PO, from 1, in print order: grouped by colour in order of first appearance, then as in the PO, or assorted packs first (most cartons first) and then solid packs by size |
| 3 | **Identifier printed** | Solid carton: buyer item number and UPC. Assorted carton: assortment ID, no UPC. A colour × size × UPC × item table closes the packing list |
| 4 | **Weight, best source first** | (a) the factory's actual packing list; (b) the packing specification: Σ (pieces × net weight per piece) + tare; (c) the PO's carton weight as gross, net = gross − tare. The source is recorded per line |
| 5 | **Carton size, best source first** | (a) factory packing list; (b) packing specification, per size for solid and the `ASSORT` row for ratio cartons; (c) the PO |
| 6 | **CBM** | L × W × H (cm) × cartons ÷ 1,000,000 |
| 7 | **Matching a factory packing-list line to a PO pack** | Item/assortment number and carton count; then size ratio and carton count; then item number alone; then ratio alone. Each factory line is used once. In the ERP the last two are only *proposals* for a person to confirm |
| 8 | **Invoice lines** | Packs grouped by style, colour and unit price. Amount = pieces × price, with the price at 4 decimals |
| 9 | **Printed totals** | Cartons, pieces, net and gross weight, CBM, and the amount in words |
| 10 | **Booking data by PO** | Container, seal, booking number, BL, shipping bill, feeder and mother vessel, ETD/ETA come from the forwarder's sheet, joined on PO number. Booked cartons are compared with packed cartons |
| 11 | **Factory references** | Invoice no., EXP no., S/C, buyer contract, vessel and BL are read from the factory's invoice when it is there, otherwise from the settings |

## 3. What the ERP must do differently

| Tool today | Risk | ERP design |
|---|---|---|
| One price setting covers all POs. The default is the PO's **net first cost** (what Wal-Mart pays), printed on a document headed with the **factory** as shipper | Fortunex's selling price can appear on a factory document, or the factory price on the buyer's | Two documents with fixed price sources (§4). The price basis is not a user option |
| With "factory price" selected, a style with no factory price **silently uses net first cost** | Wrong price on the invoice with no warning | No fallback. A missing SC price blocks the document |
| No check against the SC or against the PO's net-first-cost total (it is displayed, not compared) | Breaks the 0% price tolerance (R28/R29, [03 §4.8 rule 4](03-database-architecture.md#48-key-integrity-rules-summary)) | Rules SD-03 to SD-05 |
| Invoice numbers come from a per-browser start serial; "auto-number" renumbers every PO | Duplicate or changed numbers | `core.numbering_series`, drawn once on submit and never changed |
| HS code, description and composition are taken from the **first style** of a PO and printed on every line | Wrong customs data on multi-style POs | Held per style and destination (`mer.style_hs_code`), printed per line |
| A one-size pack whose size quantity differs from the carton quantity is changed to the carton quantity without a note | A reading error can be hidden | The ERP's Wal-Mart reader accepts this only for a "Single Item Pack" whose carton quantity is an exact multiple, otherwise it reports an error |
| A difference between packed and booked cartons, or a PO marked CHECK, is only highlighted; nothing stops printing | Documents leave with known errors | Failed rules block submission |
| Bank accounts and party addresses are typed into the file itself | Whoever has the file has the bank details; a changed file can redirect a payment | Banks come from `core.company_bank_account` and `core.party_bank_account` (encrypted, masked on screen, changed only through approval) |
| No login, approval or history | No maker–checker, no audit | Maker–checker, merchant verification, audit trail, immutable generated PDF |

## 4. Two sets of documents, never mixed

```
 Buyer PO ──► Sale Order ──► SC / GMPO ──► factory packs
   packs       order_pack      factory price        │
     │              │               │               ▼
     │              │               └──► FACTORY INVOICE + factory PL   (factory → Fortunex)
     │              │                        checked against the SC, 0% price tolerance
     │              │                                  │ accepted by Commercial
     │              └── sale price ──► BUYER COMMERCIAL INVOICE + buyer PL   (Fortunex → buyer)
     └── weights, carton sizes ──────────────►         ▲
 Forwarder booking / stuffing report ──► container, seal, vessel, BL
```

| | Factory invoice and packing list | Buyer commercial invoice and packing list |
|---|---|---|
| Table | `com.vendor_invoice`, `com.packing_list` (`side = FACTORY`) | `com.commercial_invoice`, `com.packing_list` (`side = BUYER`) |
| Shipper → buyer | Factory → Fortunex selling entity | Fortunex selling entity → customer |
| Unit price | `src.sc_line.factory_unit_price` | Sale Order price (Wal-Mart: net first cost) |
| Number | The factory's own (`SSL-WM-1000-2026`); recorded, unique per factory | The ERP's series per company |
| EXP number | Yes, the factory's export form | No |
| Seen by | Commercial, Finance, the factory | Commercial, Finance, Merchandising; **never the factory** |

The tool can prepare the **factory** set on the factory's behalf, and the ERP keeps that: Commercial can generate a factory-format draft from the SC and packs, which the factory confirms. Whether Wal-Mart's copy is really issued by the factory or by a Fortunex entity is question Q1 (§10). The answer decides the shipper block, not the data model.

## 5. Data model

Column sets are those of [06 §7.2](06-mvp-database-design.md#72-standard-column-sets).

**Order side** (built with the Sale Order, P2.3; columns listed in [06 §7.7](06-mvp-database-design.md)):

| Table | Change |
|---|---|
| `mer.order_delivery` | Buyer quote ID, department, cancel date, and the PO's printed carton, piece and value totals |
| `mer.order_pack` | Buyer assortment ID, buyer item no., gross price (first cost), carton gross weight, L × W × H as stated on the PO |
| `mer.order_pack_ratio` | Buyer item no. and UPC per size |

**New master** `mer.style_packing_spec` (the tool's style master), owned by Production Merchandising:
[B][G][SD] · `style_id` · `factory_id FK core.party` · `carton_kind` CHECK in (`SOLID`,`ASSORT`) · `size_id NULL` (NULL only for `ASSORT`) · `net_weight_pc numeric(10,4)` (SOLID rows) · `tare_weight_carton numeric(10,4)` · `length_cm`, `width_cm`, `height_cm numeric(8,2)` · `source` (`ESTIMATE`,`FACTORY_STATED`,`MEASURED`) · `valid_from`, `valid_to` · no overlapping validity per (style, factory, kind, size). The same figures serve shipment projection CBM (COM-03), container costing (COM-04) and the Retail Link carton data (RL-02).

**Commercial side** (P2.11, schema `com`):

| Table | Key columns |
|---|---|
| `com.vendor_invoice` [B][C][AI] | `factory_id` · `sales_contract_id` · `shipment_id NULL` · `invoice_no` (UNIQUE per factory) · `invoice_date` · `exp_no`, `exp_date` · `buyer_contract_no` · `currency` · totals · `status` (`DRAFT`,`SUBMITTED`,`ACCEPTED`,`REJECTED`,`CANCELLED`) |
| `com.vendor_invoice_line` [B][C] | `sc_line_id` · `style_color_id` · cartons · pieces · `unit_price` · `amount` |
| `com.commercial_invoice` [B][C][AI][R] | `invoice_no` (series) · `customer_id` · `shipment_id` · `invoice_profile_id` · payment and price term · `company_bank_account_id` · totals · `status` (`DRAFT → SUBMITTED → CHECKED → VERIFIED → RELEASED`; `CANCELLED`) |
| `com.commercial_invoice_line` [B][C] | `order_delivery_id` · `style_color_id` · HS code, description and composition (frozen copy) · cartons · pieces · `unit_price` · `amount` |
| `com.packing_list` [B][C][AI] | `side` (`FACTORY`,`BUYER`) · `layout` (`PIECE_WISE`,`CONTAINER_WISE`) · link to one vendor or commercial invoice (CHECK by `side`; NULL while it is a projection draft) · totals · `status` |
| `com.packing_list_line` [B][C] | `order_delivery_id` · `order_pack_id` · `carton_from`, `carton_to` · `cartons` GENERATED · `pack_kind` · `pcs_per_carton` · net and gross weight per carton · L × W × H · `cbm` GENERATED · `weight_source`, `dimension_source` (`FACTORY_PL`,`PACKING_SPEC`,`BUYER_PO`) · `container_id NULL` |
| `com.packing_list_line_size` [B][C] | `size_id` · `style_color_id` · `pcs_per_carton` · UPC · buyer item no. |
| `com.booking_line` [B][C] | `shipment_id` · `container_id` · `buyer_po_no`, resolved `order_delivery_id` · booked cartons, pieces, gross weight, CBM · BL, shipping bill, stuffing date |
| `com.invoice_profile` [B][C][A] | Printed defaults per customer (and factory, where needed): consignee, notify and account-and-risk **addresses as links to `core.party_address`**, department text, place of receipt, signatory, carton order, template |

Design notes:

* A packing-list line is a **carton range**, not one row per carton. Carton-level rows (SSCC / UCC-128 labels) are added only if a buyer asks for them.
* Printed values are frozen on submission, so a later change to a style, address or packing specification never changes an issued document.
* `com` reads Merchandising and Sourcing through their public interfaces; there is no foreign key back from `mer` or `src` to `com`.

## 6. Rules engine checks

Registered in `fortunex.platform.rules` by the Commercial module. They run on AI drafts and manual entry alike.

| Code | Check | Result if it fails |
|---|---|---|
| SD-01 | Size ratio = pieces per carton, for every line | Error |
| SD-02 | Σ cartons and Σ pieces = the PO's printed totals (full shipment), or ≤ ordered + buyer tolerance (part shipment) | Error |
| SD-03 | Factory invoice price = SC price, 0% tolerance | Error; a difference goes to approval |
| SD-04 | Shipped pieces ≤ SC quantity × (1 + buyer tolerance), counting earlier shipments | Error; a difference goes to approval |
| SD-05 | Buyer invoice price = Sale Order price, and a full shipment's value = the PO's printed net total (± 0.05) | Error |
| SD-06 | Invoice cartons and pieces = its packing list's | Error |
| SD-07 | Carton ranges are continuous, with no gap or overlap within a PO | Error |
| SD-08 | Gross weight > net weight > 0; carton size present | Error |
| SD-09 | Weight or size comes from the buyer PO, not the factory or the specification | Warning |
| SD-10 | Factory weight or CBM differs from the specification by more than the set tolerance | Warning |
| SD-11 | Booked cartons and pieces = packed cartons and pieces per PO | Warning at booking, error at gate 09 |
| SD-12 | HS code verified by Commercial for the destination country | Error |
| SD-13 | Factory invoice number not used before by that factory; EXP number not used on another invoice | Error |
| SD-14 | UPC matches the order's, and its check digit is valid where the buyer prints one | Warning |

## 7. AI automation analysis ([08 §9](08-ai-native-architecture.md#9-definition-of-ready-for-every-business-module))

| Question | Answer |
|---|---|
| **Triggers** | Buyer PO (`.rtf`, already read by the Wal-Mart reader); factory invoice and packing-list workbook; forwarder booking / container workbook; stuffing report. They arrive by upload, ZIP or folder drop, or the Commercial mailbox |
| **Fields** | Factory set: invoice and EXP numbers and dates, S/C and buyer-contract references, unit price, carton lines, ratios, weights, sizes. Booking: container, seal, BL, vessels, voyages, dates, cartons, weight, CBM per PO. Must match existing masters: PO, SC, style, colour, size, factory |
| **Rules** | SD-01 to SD-14 |
| **Human control** | Accepting a factory invoice, finalising a packing list and releasing to a buyer or bank are always done by a person ([08 §7](08-ai-native-architecture.md#7-autonomy-levels-and-guardrails), people-only list). Maker ≠ checker; the merchant verifies; deviations go through the approval engine |

**Readers needed in `fortunex.docintel`** (arithmetic-checked fixed readers, no model call):

| Reader | Change |
|---|---|
| `walmart_po.py` | Today it adds packs up into colour × size quantities. It must also **return the packs**: assortment ID, item number, UPC, pieces and cartons, first and net cost, carton weight and size, HS code, composition, quote ID, department. The neutral `BuyerOrder` model gains an optional `packs` list |
| `factory_pl_invoice.py` (new) | The factory workbook: `PACKING LIST` and `COMMERCIAL INVOICE` sheets, columns found by heading |
| `forwarder_booking.py` (new) | The booking / container workbook: vessel block, then one row per PO and container. The same sheet received twice must not be counted twice |

## 8. User flow

1. **Draft packing list** (COM-03): created from the order's packs and the packing specification; gives cartons and CBM for projection and container costing.
2. **Factory documents** (COM-08): the factory's workbook becomes a draft in the Document Inbox. Review shows the PO, SC and factory figures side by side, with each rule's result.
3. **Booking data** (COM-05/07): the forwarder's sheet fills container, seal, vessel and BL.
4. **Buyer documents** (COM-08): generated from the accepted quantities at the sale price; maker submits, checker checks, merchant verifies, then released.
5. **Output:** PDF and Excel per PO from versioned templates (including the factory's layout), a ZIP for a selection, and the piece-wise or container-wise packing list.

**Volume:** a batch can hold 1,000 POs. Import, checking and generation run as background jobs with progress per PO; one bad PO never stops the batch. Lists filter by shipment, batch, style, colour and destination, as the tool does.

## 9. Delivery and replacing the tool

| When | What |
|---|---|
| P2.3 Sale Order (Sprint 2) | Pack columns on the order tables; the Wal-Mart reader returns packs. **This must not wait**: an order imported without its packs would have to be imported again before documents could be made |
| P2.9 Production follow-up (Sprint 4) | `mer.style_packing_spec`, with import of the tool's exported style master (`style_master.json`) |
| P2.11 (Sprint 4) | Draft packing list for projection; booking reader |
| P2.11 (Sprint 5) | Factory reader, factory and buyer documents, rules SD-01 to SD-14, templates |

**Done when:** for one real shipment of at least 50 POs, the ERP's cartons, pieces, weights, CBM and amounts equal the tool's for every PO, and every difference is explained by §3. Commercial then stops using the tool.

**Until then,** the tool stays in use with these precautions:

* choose the price basis deliberately for each document, and fill in the factory price for every style when using "factory price";
* one person holds the invoice number series;
* export the style master regularly, because it exists only in that browser;
* do not share the HTML file outside Commercial, because it contains bank details.

## 10. Questions for Commercial

| # | Question | Needed by |
|---|---|---|
| Q1 | On Wal-Mart shipments, who issues the invoice that Wal-Mart receives: the factory (on account of Fortunex) or a Fortunex entity? At which price does each copy go out? | 25 Jan |
| Q2 | Invoice series: the tool uses the factory's style (`SSLWM10002026`), the discovery found `CI/26-27/0001`. Which one for buyer invoices? | 25 Jan |
| Q3 | One invoice per PO always, or can one invoice cover several POs for other buyers? (The design allows both.) | 25 Jan |
| Q4 | Is 0.85 kg the right default carton tare, and which weight and CBM difference is acceptable (SD-10)? | 25 Jan |
| Q5 | Which other buyers need these documents from packs, and in which layouts? | 25 Jan |
