# 7. MVP Database Design (30-Day Scope)

**Status:** Draft for business review · **Version:** 1.0 · 2026-12-09
**Basis:** [Business Discovery](../discovery/01-business-discovery.md) · [ADR-0001 Replace Mozart](../adr/0001-replace-mozart.md)

**MVP scope (the order spine Mozart handles today for Merchandising):**
- Platform, Administration and Masters (party with stable codes, structured payment terms, colours, sizes, buyer seasons, HS codes)
- Style
- **Sale Order** (FOB/CMPT, FOB/DDP/LDP, deliveries, channels, packs, colour × size)
- **Order Costing** (2-step approval, internal expenses, margin)
- **Factory allocation → Sales Contract / GMPO** (multi-style, Rev n + date)
- **CBD**
- SOP approval engine with Day-N escalation
- Buyer-wise T&A
- Contract summary reporting
- Migration from Mozart / Excel

**Next increments (schemas exist, tables designed in their month):** CMPT BOM/RMPO and PD/sampling (M2–M3), Commercial & Logistics with shipment gates and Quality (M2), Finance (M4), HR (M5). Changes from v0.9: commission removed; buyer order → sale order; factory PO → sales contract; entities = HK/UAE/US companies; Quality moved to month 2.

This document is the contract the Django models implement. Any deviation is changed here in the same pull request.

---

## 7.1 Design decisions

| # | Question | Decision | Evidence / reason |
|---|---|---|---|
| M1 | Masters per company or group? | **Party, item, colour, size, season, payment term, HS code are group-level.** `core.party_company` says which selling entities trade with a party | The same buyers and factories are served by Fortunex HK, Hopelink, Innovative… (contract summary) |
| M2 | Party identity | Every party has a **stable short code** (2–8 chars: `WAL`, `WMCA`, `AERO`, `SIM`, `GRGL`). It is used inside SC numbers and never reused | SC numbers `FL-WAL-SSL-26110` embed buyer and factory codes |
| M3 | Party activation | New parties start `PENDING_APPROVAL` and become `ACTIVE` only after approval; a de-duplication check runs on name + country | Business rule `party_default_active = false`; Walmart ×4, YKK ×3 duplicates in Mozart |
| M4 | Customer vs end customer | `sale_order.customer_id` = who we invoice (e.g. Catalyst Creative Group). `end_customer_id` = the retailer behind it (e.g. Walmart, Kohl's). `brand_id` = the label | Catalyst buys for Walmart brands; freight sheet shows Catalyst → Kohl's |
| M5 | Order type and price term | `order_type` ∈ {FOB, CMPT} per Sale Order (chosen by the merchant, not per buyer). `price_term` ∈ {FOB, DDP, LDP, FCA} | Business rule `buying_house_flow`; lifecycle MER-02 |
| M6 | Buyer PO granularity | Buyer PO number lives on the **delivery** (one Sale Order can hold many buyer POs; one delivery = one PO / channel / destination / date) | Walmart and Aeropostale POs per DC/channel; contract summary lists several POs per style |
| M7 | Packs | Pack blocks and size ratios are stored (`order_pack`, `order_pack_ratio`). The colour × size breakdown is **derived** from packs when packs exist, entered directly otherwise | Fortunex's pack-details tools (IS / store REPL / ECOM) |
| M8 | Price basis | Sale price can be per piece, pack, carton or dozen (`price_basis`); value is always computed to a per-piece equivalent for reporting | Register #42 carton/pack-wise price |
| M9 | Margin | **Order costing** holds the sale price, factory price (FOB or CMPT rate), material cost (CMPT) and **internal expenses** (freight, duty, tariff, finance, commercial reserves). Margin = sale − factory − materials − internal expenses. The **CBD** snapshots these per SC for Commercial | Lifecycle MER-04, COM-02, COM-04 |
| M10 | Sales Contract shape | One SC = one selling entity + one factory + one buyer, many styles (20–30). Lines at **delivery** level (style × delivery/PO) with factory price. Projection SCs allowed (lines on style without delivery, mapped later with balance qty) | Register #35; contract summary |
| M11 | SC numbering | Master SC no. `{entity prefix}-{buyer code}-{factory code}-{YY}{serial}`. The serial is **group-wide per calendar year** (2601, 2602… shared by all entities, as in the SC SL register). Revisions keep the number and add `Rev n` + date | SC SL 2026 register; banks reject an SC without Rev + date |
| M12 | Approvals | Approval **policies** encode the SOP matrix: fixed approver roles per document, scoped to the business team; due on the business day (Day 1 / Day 2); reminder at due time; escalation to Management the next business day; no value limits; maker ≠ checker | ERP Entry SOP, rule R41 |
| M13 | Business team | `core.business_team` (Team Vandana, Amit, Rani…) is a first-class dimension on style, sale order and SC, and a data scope | Organisation; buyer → team map |
| M14 | Payment terms | Structured: term type, advance %, days and **base event** (invoice, BL, ROG, delivery, documents). The original text is kept as `label` | 38 free-text terms in `payment terms.xlsx` |
| M15 | Seasons | Group-level, optionally buyer-specific (`S1-26`, `C3A-25`, `HO25`, `FYE2028`) | Quick-setup masters |
| M16 | Migration traceability | Every migrated row links to `core.external_ref` (source system + source id + batch) | ADR-0001 consequence 2 |
| M17 | Numbers & money | UUIDv7 keys; money `numeric(18,4)` + currency; USD is the functional currency of all selling entities (configurable per company) | Group COA entity profiles |
| M18 | Deletion | Soft delete on masters and drafts; approved documents are only cancelled or revised | Audit requirement |

---

## 7.2 Standard column sets

| Tag | Columns |
|---|---|
| **[B] Base** | `id uuid PK` (UUIDv7) · `created_at timestamptz` · `created_by uuid FK adm.user` · `updated_at` · `updated_by` · `row_version int` (optimistic lock) |
| **[G] Group** | `group_id uuid NOT NULL FK core.tenant_group` — group-level RLS |
| **[C] Company** | `company_id uuid NOT NULL FK core.company` — selling entity, company-level RLS |
| **[L] Location** | `location_id uuid NOT NULL FK core.location` — must belong to `company_id` (composite FK) |
| **[SD] Soft delete** | `is_deleted bool` · `deleted_at` · `deleted_by`; unique indexes are partial `WHERE NOT is_deleted` |
| **[X] Extension** | `ext jsonb default '{}'` — buyer-specific custom fields validated by `core.custom_field_def` |
| **[A] Active** | `is_active bool default true` |
| **[AI] AI provenance** | `ai_generated bool NOT NULL DEFAULT false` · `ai_confidence numeric(5,2)` · `ai_reviewed_by uuid FK adm.user` · `ai_reviewed_at timestamptz` · `ai_draft_id uuid` — on every document and master table AI may create; CHECKs and rules in [08 §8.1](08-ai-native-architecture.md#81-ai-provenance-column-set). Not on approval, audit, identity or tenancy tables. Business tables in §7.7 and §7.9 take `[AI]` when they are built |
| **[R] Revisioned document** | `revision_no smallint default 0` · `revision_date date` · `revision_reason text` · snapshot rows in a `*_revision` table |

Types: `money` = `numeric(18,4)`, `qty` = `numeric(18,4)`, `rate` = `numeric(18,8)`, `pct` = `numeric(9,6)`, `code` = `varchar(30)`, `name` = `varchar(200)`. All FKs `ON DELETE RESTRICT`. Codes upper-case and trimmed (CHECK).

---

## 7.3 Schema `core` — tenancy

### core.tenant_group
[B][A] · `code` UNIQUE · `name` · `reporting_currency char(3)` default `USD`

### core.company  (legal / selling entity)
[B][G][A][X]
| Column | Type | Rules |
|---|---|---|
| code | code | UNIQUE (group_id, code): `FX`, `HL`, `RG`, `IG`, `DTL`, `AR`, `FUS` |
| legal_name | name | NOT NULL |
| doc_prefix | varchar(4) | prefix used in SC numbers: `FL` (Fortunex), `IG` (Innovative)… |
| country_code | char(2) FK | HK, AE, US |
| functional_currency | char(3) FK | default `USD`; locked once documents exist |
| fiscal_year_start_month | smallint | CHECK 1–12; default 4 (Apr–Mar) — **confirm per entity** |
| tax_registration | jsonb | e.g. UAE TRN, HK BR no., US EIN |
| bank_accounts | — | in `core.company_bank_account` |
| represented_by_party_id | uuid FK core.party | the same entity as a party, for intercompany (e.g. Fortunex USA Corp) |
| letterhead_attachment_id | uuid FK core.attachment | |

### core.company_bank_account
[B][C][A] · `bank_party_id FK core.party` (role BANK) · `branch_name` · `swift_code varchar(11)` · `account_no_masked varchar(40)` · `account_no_enc bytea` · `currency char(3)` (one row per currency, even on a multi-currency account) · `purpose` CHECK in (`COLLECTION`,`PAYMENT`,`BOTH`) · `is_default_collection bool`
*Built 13 December 2026 ([guide](../modules/company-banks.md)), with `beneficiary_name`, `bank_address`, `iban_masked`, `iban_enc`, `numbers_differ`, `is_active`, `details_changed_by`, `verified_by`, `verified_at`. `currency` is empty when the bank's document states none.*

### core.location  (office / branch)
[B][C][A] · `code` UNIQUE (company_id, code) · `name` · `location_type` CHECK in (`HEAD_OFFICE`,`OFFICE`,`LIAISON_OFFICE`,`SAMPLING_UNIT`) · `country_code` · `timezone` · `address jsonb` · UNIQUE (company_id, id)
*The Dhaka liaison office is one location used by all teams. The location belongs to Fortunex Ltd (FX); staff create documents for any entity they have access to.*

### core.business_team
[B][G][A] · `code` (`VANDANA`, `AMIT`, `RANI`, `REEMA`, `SAIFUR`, `RUPA`, `ARUN`) · `name` · `product_focus varchar(100)` · `is_active` · UNIQUE (group_id, code)
*Changed: no `head_user_id`; the head is the member with `team_role = HEAD`, because a team can have two ([design](../modules/role-and-data-scope.md)).*

### core.business_team_member
[B][G] · `business_team_id FK` · `user_id FK` · `team_role` CHECK in (`HEAD`,`MANAGER`,`MERCHANT`,`PD`,`PRODUCTION`,`DATA_ENTRY`,`TECHNICAL`) · `valid_from` · `valid_to` · no overlapping membership of the same person (EXCLUDE with `btree_gist`)

### core.department
[B][G][A] · `code` · `name` · `parent_id` · controlled list (Merchandising, Quality Assurance, Commercial, Accounts & Finance, Internal Audit, Design & Development, Technical, Admin, HR, IT, Compliance)

### core.fiscal_year / core.fiscal_period
Per company, as v0.9: `code` (`2026-27`), dates, `status` (`OPEN`/`CLOSED`); periods 1–12 with `OPEN`/`SOFT_CLOSED`/`CLOSED`; no overlapping years (EXCLUDE with `btree_gist`).

### core.business_holiday  (business calendar) — *implemented (Sprint 1)*
[B][G] · `location_id FK NULL` (NULL = holiday for the whole group) · `holiday_date date` · `name varchar(200)` · UNIQUE (group_id, COALESCE(location_id, nil), holiday_date)
*Weekly off-days come from `core.location.weekend_days` (ISO weekdays: Dhaka `[5,6]` Fri–Sat; HK/UAE `[6,7]` Sat–Sun). A business day ends at `FORTUNEX.BUSINESS_DAY_END` (default 18:00) in the location's time zone. Used by the approval SLA (§7.8) and later by T&A.*

---

## 7.4 Schema `core` — reference data and masters

### Global (seeded, no tenant column)
| Table | Key | Columns |
|---|---|---|
| core.currency | uuid, `code char(3)` UNIQUE | name, symbol, minor_units (0–4), `is_active` — ISO 4217, 32 seeded, 11 active (USD, EUR, GBP, HKD, AED, BDT, INR, CNY, CAD, MXN, CLP); FKs use the code. RLS: everyone reads, the application may update (switch on), never insert or delete |
| core.country | uuid, `code char(2)` UNIQUE | name — ISO 3166-1, 249 seeded from the pinned `tzdata` package; read-only for the application (SELECT policy only) |
| core.port | uuid | `unlocode varchar(5)` UNIQUE, name, country_code, port_type (`SEA`,`AIR`,`LAND`,`MULTI`) |
| core.uom | `code varchar(10)` | name, uom_class, decimals — PCS, DZN, SET, PACK, PAIR, MTR, YDS, KG, LBS, GROSS, CONE, ROLL, CTN, SQM |
| core.uom_conversion | uuid | from_uom, to_uom, factor |
| core.incoterm | `code varchar(3)` | name, version |

### core.exchange_rate
[B][G] · `from_currency` · `to_currency` (FKs to active currencies; CHECK different) · `rate_date` · `rate_type` (`SPOT`,`BANK_BUY`,`BANK_SELL`,`BUDGET`) · `rate numeric(20,8)` CHECK > 0 (1 from = rate to) · `source` · UNIQUE (group_id, from, to, rate_date, rate_type) · *implemented*: the lookup takes the latest rate on or before a date and inverts the opposite pair when only that exists

### core.price_term
[B][G][A] · `code` (`FOB`,`DDP`,`LDP`,`FCA`,`CIF`) · `name` · `fortunex_handles_import bool` (true for DDP/LDP → ISF, broker, trucker in M2)

### core.payment_term  (structured)
[B][G][A]
| Column | Type | Rules |
|---|---|---|
| code | code | UNIQUE (group_id, code), e.g. `PT-022` |
| label | varchar(120) | original text, e.g. "30% ADVANCE 70% AGAINST BL COPY" |
| term_type | varchar(15) | CHECK in (`TT`,`LC_SIGHT`,`LC_USANCE`,`DA`,`DP`,`OPEN_ACCOUNT`,`NET`) |
| advance_pct | pct | default 0, CHECK 0–100 |
| balance_days | smallint | CHECK ≥ 0 |
| base_event | varchar(15) | CHECK in (`INVOICE`,`BL`,`SHIPMENT`,`DELIVERY`,`ROG`,`DOCUMENTS`,`NONE`) |
| applies_to | varchar(10) | CHECK in (`CUSTOMER`,`SUPPLIER`,`BOTH`) |
*The 38 existing strings are mapped one by one during migration; unmapped strings block go-live of that party.*

### core.season
[B][G][A] · `code varchar(20)` CHECK `^[A-Z0-9][A-Z0-9-]{1,19}$` (`SS26`, `S1-26`, `C3A-25`, `HO25`, `FYE2028`) · `name` · `season_type` CHECK in (`SPRING`,`SUMMER`,`FALL`,`WINTER`,`HOLIDAY`,`BUYER_CYCLE`,`YEAR`) · `year smallint` CHECK 2000–2100 · `buyer_id FK core.party NULL` (buyer calendar; must be an active customer) · `start_date`, `end_date` CHECK end ≥ start · `sequence` · `is_active` (open for new orders) · UNIQUE (group_id, code) · *implemented ([guide](../modules/master-data.md))*

### core.product_category / core.garment_type
[B][G][A] · tree of categories (`APPAREL › TOPS › KNIT_TOPS`…) with `hs_chapter varchar(4)`; garment types (`T_SHIRT`, `POLO`, `SHIRT`, `SWEATER`, `DENIM_PANT`…) as a flat list.

### core.color  (colour library, ~600 seeded)
[B][G][A] · `code varchar(40)` UNIQUE (group_id, code) · `name` · `hex char(7)` · `pantone_ref varchar(30)`

### core.size_range / core.size  (~670 rows seeded)
As v0.9: `size_range(code e.g. A-XXS-5XL, name)`, `size(size_range_id, size_code, sort_order)` with UNIQUE (range, code) and (range, sort_order).

### core.hs_code
[B][G][A] · `destination_country char(2)` · `hts_code varchar(14)` · `description` · `duty_pct pct` · `additional_tariff_pct pct` · `effective_from date` · `effective_to date` · `source` (`BROKER`,`CUSTOMS_SITE`) · UNIQUE (group_id, destination_country, hts_code, effective_from)

### core.delay_reason
[B][G][A] · `code` · `name` · `category` (`BUYER`,`FACTORY`,`SUPPLIER`,`INTERNAL`,`LOGISTICS`,`FORCE_MAJEURE`)

### core.party  *(implemented, [guide](../modules/master-data.md))*
[B][G][AI] — buyers, brands, end customers, factories, suppliers and service providers are **roles** of one party. Never deleted, so no [SD]: the status keeps the history. [X] is added with custom fields.
| Column | Type | Rules |
|---|---|---|
| code | varchar(8) | **stable short code**, UNIQUE (group_id, code) over all rows (never reused, also after rejection or merge); CHECK `^[A-Z0-9]{2,8}$`; frozen once the party leaves DRAFT |
| name | varchar(200) | NOT NULL, not blank (CHECK); GIN trigram index (`pg_trgm`); not address-like (domain rule) |
| name_key | varchar(200) | normalised name (case, accents, punctuation, legal suffixes removed) for the duplicate check; indexed with group_id |
| short_name | varchar(60) | |
| business_scope | varchar(15) | CHECK in (`INTERNATIONAL`,`DOMESTIC`); CHECK DOMESTIC ⇒ country BD |
| country_code | char(2) FK core.country | NOT NULL |
| tax_ids | jsonb | `{BIN, TIN, VAT, EIN, TRN, GST, IEC}`; a shared tax id counts as a duplicate |
| default_currency | char(3) FK core.currency | must be active |
| default_payment_term_id / default_price_term | | *added with the Terms masters* |
| parent_party_id | uuid FK core.party | parent company, or the **owner of a brand** (a customer / end customer); no self-reference (CHECK), no cycles (service) |
| is_related_party | bool | Simba Fashions, Fortunex USA Corp… |
| website, notes | varchar | |
| status | varchar(20) | CHECK in (`DRAFT`,`PENDING_APPROVAL`,`ACTIVE`,`ON_HOLD`,`BLOCKED`,`REJECTED`,`MERGED`) |
| status_reason | varchar(300) | why on hold / blocked / merged / returned |
| merged_into_id | uuid FK core.party | CHECK set ⇔ status MERGED; not itself |
| approved_by, approved_at | | set by the approval engine handler (policy `PARTY`); CHECK both or neither |
| [AI] | | `ai_generated`, `ai_confidence`, `ai_reviewed_by/at`, `ai_draft_id` — AI drafts a party from a document; approval marks it reviewed |

### core.party_role
[B][G] · `party_id` · `role` CHECK in (`CUSTOMER`,`BRAND`,`END_CUSTOMER`,`FACTORY`,`MATERIAL_SUPPLIER`,`FORWARDER`,`CARRIER`,`CUSTOMS_BROKER`,`TRUCKER`,`CFS`,`BANK`,`TEST_LAB`,`INSPECTION_AGENCY`,`COURIER`) · UNIQUE (party_id, role)

### core.party_company
[B][G] · `party_id` · `company_id` · UNIQUE (party_id, company_id). Which teams serve a buyer is in `core.business_team_customer` ([design](../modules/role-and-data-scope.md#4-database)): one buyer can have several teams (Walmart USA has three).

### core.party_address / core.party_contact
[B][G] · address: `address_type` CHECK in (`BILLING`,`SHIPPING`,`FACTORY`,`OFFICE`,`NOTIFY`,`WAREHOUSE_DC`), `label` (e.g. "DC 6094"), line1 and city required (CHECK), line2, state, postal_code, `country_code FK`, `is_default` — partial UNIQUE (party, address_type) WHERE is_default. Contact: name (CHECK not blank), job_title, email, phone, `receives_documents` (needs an e-mail), `is_primary` — partial UNIQUE (party) WHERE is_primary.

### core.factory_profile / core.factory_certification / core.supplier_profile
[B][G] · factory profile (1:1): `capabilities text[]` CHECK ⊆ (`WOVEN`,`KNIT`,`SWEATER`,`DENIM`,`OUTERWEAR`,`SWIMWEAR`,`INTIMATES`,`SPORTSWEAR`,`WORKWEAR`,`KIDSWEAR`,`HOME_TEXTILE`,`ACCESSORIES`,`PRINTING`,`EMBROIDERY`,`WASHING`,`DYEING`), `monthly_capacity_pcs` CHECK 1–10,000,000, `sewing_lines`, `employee_count`, notes. Certification: `cert_type` CHECK in (`AMFORI_BSCI`,`SEDEX_SMETA`,`WRAP`,`FCCA`,`BETTER_WORK`,`HIGG_FEM`,`HIGG_FSLM`,`OEKO_TEX`,`GOTS`,`OCS`,`GRS`,`BCI`,`ISO_9001`,`ISO_14001`,`RSC`,`NIRAPON`,`OTHER`), certificate_no, issued_by, `valid_from`, `valid_until` CHECK until ≥ from, UNIQUE (party, cert_type, certificate_no), index (group, valid_until) for expiry. Supplier profile (1:1): `material_categories text[]` CHECK ⊆ (`FABRIC`,`YARN`,`TRIMS`,`ZIPPER`,`LABEL`,`THREAD`,`PACKING`,`ACCESSORIES`,`CHEMICAL`), `lead_time_days` CHECK ≤ 365, minimum_order, notes.

### core.party_bank_account
As v0.9: factories' banks (up to two on an SC) with SWIFT and **encrypted** account numbers (Key Vault keys). Built with the Sales Contract (P2.5).

### core.numbering_series / core.numbering_counter
[B][G]
| Column | Rules |
|---|---|
| doc_type | `SALE_ORDER`, `ORDER_COSTING`, `SALES_CONTRACT`, `STYLE_REF`, … |
| scope | CHECK in (`GROUP`,`COMPANY`,`LOCATION`) — **SALES_CONTRACT uses GROUP** (one serial across entities) |
| company_id / location_id | NULL unless scope requires |
| pattern | tokens `{EP}` entity prefix, `{BUYER}` and `{FACTORY}` party codes, `{FY}` (`26-27`), `{YY}` (`26`), `{SEQ:n}` |
| reset_policy | `NEVER`, `CALENDAR_YEAR`, `FISCAL_YEAR` |
| gap_free | bool |

Examples: SC `{EP}-{BUYER}-{FACTORY}-{YY}{SEQ:2}` → `FL-WAL-SSL-26110`; Sale Order `SO/{EP}/{FY}/{SEQ:5}` → `SO/FL/26-27/00012`; Costing `CST/{FY}/{SEQ:5}`.
Counter: `(series_id, period_key) PK`, `next_value`; allocated with `SELECT … FOR UPDATE` inside the document transaction. A serial is assigned when the document is **submitted**, not on draft save, to keep the series gap-free.

### core.attachment / core.document_type
`attachment` as v0.9 (entity_type, entity_id, blob_path, sha256, scan_status, versions) plus `document_type_id`.
`document_type` [B][G][A] · `code` (`BUYER_TECH_PACK`, `INTERNAL_TECH_PACK`, `BUYER_PO`, `MEASUREMENT_CHART`, `QUALITY_REPORT`, `TECHNICAL`, `COSTING_SHEET`, `SC_SIGNED`, `OTHER`) · `applies_to_entity` · `is_confidential bool`

### core.external_ref  (migration & integration traceability)
`id` · `entity_type` · `entity_id` · `source_system` CHECK in (`MOZART`,`BK_MANUFACTURING`,`EXCEL`,`TALLY`,`SIMBA`,`RETAIL_LINK`) · `source_id varchar(120)` · `import_batch_id FK adm.import_job` · `imported_at` · UNIQUE (source_system, source_id, entity_type)

### core.custom_field_def, core.outbox_event, core.notification
As v0.9.

---

## 7.5 Schema `adm` — identity & access

As v0.9 (`user` linked to Entra ID, `permission`, `role`, `role_permission`, `user_company_access`, `user_role`, `delegation`, `import_job`, `system_setting`), with the changes below. **Columns, constraints and RLS of the role, scope, team and delegation tables: [Role & Data Scope design](../modules/role-and-data-scope.md#4-database)** (tables built 13 December 2026).

### adm.data_scope
[B][G] · `user_id` · `company_id NULL` · `scope_type` CHECK in (`BUSINESS_TEAM`,`CUSTOMER`) · `business_team_id FK NULL` · `party_id FK NULL` · `access` CHECK in (`VIEW`,`WORK`) · validity, reason, revocation
*Extra access only. The normal scope comes from the role (`adm.role.default_scope`: `ALL`, `BUSINESS_TEAM`, `OWN_RECORDS`, `NONE`) and from team membership: merchants and Business Heads see their team; Management and Commercial see `ALL`.*

### adm.role (seeded system roles, from the SOP)
`MANAGEMENT`, `BUSINESS_HEAD`, `MERCH_MANAGER`, `MERCHANT`, `DATA_ENTRY`, `PD_MANAGER`, `PRODUCTION_MANAGER`, `TECHNICAL`, `QA`, `RL_TEAM`, `INTERNAL_AUDIT`, `COMMERCIAL_HEAD`, `COMMERCIAL_EXEC`, `ACCOUNTS_HEAD`, `ACCOUNTS_EXEC`, `HR`, `SYSTEM_ADMIN`, `VIEWER`.

### adm.business_rule
[B][G] · `rule_key varchar(80)` (the 44 keys from `Fortunex_Business_Rules.xlsx`, e.g. `requires_approval_sales_order`) · `company_id NULL` · `value jsonb` · `status` (`CONFIRMED`,`TO_CONFIRM`) · UNIQUE (group_id, rule_key, COALESCE(company_id, nil))

---

## 7.6 Schema `audit`

Unchanged from v0.9: `audit.audit_log` (append-only, monthly partitions, SHA-256 hash chain per company, insert-only privileges) and `audit.access_log`.

---

## 7.7 Schema `mer` — Style, Sale Order, Costing, T&A

### mer.style
[B][G][SD][X]
| Column | Type | Rules |
|---|---|---|
| style_no | varchar(60) | buyer style no.; UNIQUE (group_id, customer_id, style_no, season_id) WHERE NOT is_deleted |
| internal_ref | varchar(40) | numbering `STYLE_REF` |
| customer_id | uuid FK core.party | role CUSTOMER |
| brand_id | uuid FK core.party NULL | not mandatory (`style_brand_required = false`) |
| end_customer_id | uuid FK core.party NULL | |
| season_id | uuid FK core.season | |
| business_team_id | uuid FK core.business_team | NOT NULL; drives scope |
| product_category_id, garment_type_id | uuid FK | |
| gender | varchar(10) | `MEN`,`WOMEN`,`BOYS`,`GIRLS`,`UNISEX`,`INFANT`,`KIDS` |
| fabric_type | varchar(10) | `KNIT`,`WOVEN`,`SWEATER`,`DENIM`,`OTHER` |
| description | varchar(500) | |
| fabric_description | varchar(300) | composition, GSM / gauge |
| size_range_id | uuid FK | |
| main_image_attachment_id | uuid FK | |
| status | varchar(15) | `DEVELOPMENT`,`SELECTED`,`ORDERED`,`DROPPED`,`ARCHIVED` |

*Style is group-level because the same style can be sold through different entities.*

### mer.style_color
[B][G][SD] · `style_id` · `color_id FK core.color NULL` · `buyer_color_code varchar(40)` · `buyer_color_name varchar(100)` · `sort_order` · UNIQUE (style_id, buyer_color_code)

### mer.style_hs_code
[B][G] · `style_id` · `destination_country char(2)` · `hs_code_id FK core.hs_code` · `verified_by` (Commercial) · `verified_at` · UNIQUE (style_id, destination_country)

### mer.sale_order  (aggregate root)
[B][C][L][SD][X][R]
| Column | Type | Rules |
|---|---|---|
| doc_no | varchar(40) | `SALE_ORDER` series; UNIQUE (company_id, doc_no) |
| business_team_id | uuid FK | NOT NULL |
| customer_id | uuid FK core.party | role CUSTOMER; linked to `company_id` via party_company |
| end_customer_id | uuid FK NULL | |
| brand_id | uuid FK NULL | |
| season_id | uuid FK | |
| order_type | varchar(5) | CHECK in (`FOB`,`CMPT`); NOT NULL |
| price_term | code FK core.price_term | NOT NULL |
| order_basis | varchar(12) | CHECK in (`PROJECTION`,`CONFIRMED`) — a projection is not a PO |
| buyer_reference | varchar(80) | MBP file / confirmation ref (POs are on deliveries) |
| order_date | date | |
| currency | char(3) | default USD |
| payment_term_id | uuid FK | customer term |
| merchant_id | uuid FK adm.user | NOT NULL |
| total_qty | qty | maintained |
| total_sale_value | money | maintained |
| total_factory_value | money | maintained from approved SC lines |
| status | varchar(15) | see below |
| status_reason | text | required for `ON_HOLD`, `CANCELLED` |
| approved_at, approved_by | | |

**Status:** `DRAFT → SUBMITTED → APPROVED → IN_WORK → PARTIALLY_SHIPPED → SHIPPED → CLOSED`; `SUBMITTED → DRAFT` (rejected); `APPROVED/IN_WORK → REVISING → APPROVED` (Management approves revisions); `ON_HOLD` ↔ previous; `CANCELLED`. Lines are editable only in `DRAFT` and `REVISING`.

### mer.sale_order_revision
[B][C] · `sale_order_id` · `revision_no` · `revision_date` · `snapshot jsonb` · `diff jsonb` · `reason text NOT NULL` · `source` (`BUYER_PO_REVISION`,`INTERNAL`) · `approval_request_id` · UNIQUE (sale_order_id, revision_no)

### mer.sale_order_style
[B][C] · `sale_order_id` · `line_no` · `style_id` (same customer — domain rule) · `costing_id FK mer.costing NULL` (approved order costing; required before SC) · `unit_price money` (default sale price) · `price_basis` CHECK in (`PCS`,`PACK`,`CARTON`,`DOZEN`) · `pcs_per_price_unit int` default 1 · `uom` default `PCS` · `total_qty` · `total_value` · `status` (`ACTIVE`,`CANCELLED`) · UNIQUE (sale_order_id, line_no), UNIQUE (sale_order_id, style_id)

### mer.order_delivery
[B][C]
| Column | Type | Rules |
|---|---|---|
| sale_order_style_id | uuid FK | |
| delivery_no | smallint | UNIQUE (sale_order_style_id, delivery_no) |
| buyer_po_no | varchar(60) | NULL only while `order_basis = PROJECTION`; UNIQUE (company_id, customer, buyer_po_no, style) via domain check |
| channel | varchar(12) | CHECK in (`BULK`,`INITIAL_SET`,`STORE_REPL`,`ECOM`) |
| ex_factory_date | date | NOT NULL |
| handover_date | date | CHECK ≥ ex_factory_date |
| in_store_date | date | buyer's in-store / DDP date |
| ship_mode | code | `SEA`,`AIR`,`SEA_AIR`,`COURIER` |
| destination_country | char(2) | |
| destination_port_id | uuid FK core.port | |
| ship_to_address_id | uuid FK core.party_address NULL | DC / warehouse |
| buyer_quote_id | varchar(40) | Wal-Mart Quote Id (QID); printed on the packing list and invoice |
| buyer_department | varchar(20) | |
| buyer_cancel_date | date | last date the buyer accepts shipment |
| po_printed_cartons, po_printed_qty, po_printed_value | int, qty, money NULL | the PO's own totals, kept to reconcile shipping documents |
| total_qty, total_value | | maintained |
| status | varchar(10) | `OPEN`,`PARTIAL`,`SHIPPED`,`CANCELLED` |

### mer.order_pack
[B][C] · `order_delivery_id` · `pack_code varchar(30)` (buyer pack id) · `pack_type` CHECK in (`SINGLE`,`SOLID`,`RATIO`,`ASSORTED`) · `number_of_packs int CHECK > 0` · `units_per_pack int` (maintained = Σ ratio) · `pack_price money NULL` · `pack_upc varchar(20)` · `buyer_assortment_id varchar(30)` · `buyer_item_no varchar(30)` · `buyer_gross_price money NULL` (Wal-Mart first cost; the sale price is the net first cost) · `carton_gross_weight_kg numeric(10,4)` · `carton_length_cm`, `carton_width_cm`, `carton_height_cm numeric(8,2)` (as stated on the PO; NULL if not) · UNIQUE (order_delivery_id, pack_code)
*Wal-Mart: `pack_code` = the PO's Pack #. Packs are kept on import because the packing list and commercial invoice are built from them ([09](09-shipping-documents.md)).*

### mer.order_pack_ratio
[B][C] · `order_pack_id` · `style_color_id` · `size_id` · `ratio_qty int CHECK > 0` · `buyer_item_no varchar(30)` · `upc varchar(20)` · UNIQUE (order_pack_id, style_color_id, size_id)

### mer.order_line_breakdown
[B][C]
| Column | Type | Rules |
|---|---|---|
| order_delivery_id | uuid FK | |
| style_color_id | uuid FK | same style (domain rule) |
| size_id | uuid FK | in the style's size range |
| qty | qty | CHECK > 0 |
| unit_price | money | per piece equivalent, CHECK ≥ 0 |
| line_value | money | GENERATED (qty × unit_price) STORED |
| upc | varchar(20) | |
| source | varchar(12) | CHECK in (`DIRECT`,`PACK_DERIVED`,`IMPORTED`) |
| status | varchar(10) | `ACTIVE`,`CANCELLED` |
UNIQUE (order_delivery_id, style_color_id, size_id). **Rule:** when packs exist for a delivery, qty = Σ(ratio × packs) for that colour/size (checked on submit).

### mer.costing  (development or order costing)
[B][G][SD][R]
| Column | Type | Rules |
|---|---|---|
| doc_no | varchar(40) | `ORDER_COSTING` series |
| style_id | uuid FK | |
| sale_order_style_id | uuid FK NULL | set for order costing |
| company_id | uuid FK NULL | selling entity (order costing) |
| costing_stage | varchar(12) | CHECK in (`DEVELOPMENT`,`ORDER`) — development costing arrives in M3; MVP uses `ORDER` |
| copied_from_costing_id | uuid FK NULL | development → order copy (PD-14) |
| round_no | smallint | |
| order_type | varchar(5) | `FOB`,`CMPT` |
| price_term | code | |
| factory_id | uuid FK core.party NULL | designated factory for CM/CMPT |
| currency | char(3) | |
| quantity_basis | qty | qty the costing is valid for |
| sale_price | money | per piece |
| factory_price | money | per piece: FOB price (FOB) or CMPT rate (CMPT) |
| material_cost | money | per piece, CMPT only (Σ lines supplied by Fortunex) |
| internal_expense | money | per piece (Σ internal expense lines) |
| margin_amount | money | maintained: sale − factory − material − internal |
| margin_pct | pct | maintained |
| status | varchar(15) | `DRAFT → SUBMITTED → APPROVED_L1 → APPROVED`; `REJECTED → DRAFT` (loop B) |

### mer.costing_line
[B][G] · `costing_id` · `line_group` CHECK in (`FABRIC`,`YARN`,`TRIMS`,`ACCESSORIES`,`PACKING`,`CM`,`CMPT`,`WASH`,`PRINT_EMB`,`TESTING`,`OTHER`) · `description` · `item_ref varchar(80)` (item master link arrives with BOM in M2) · `consumption numeric(12,4)` · `uom` · `wastage_pct` · `rate money` · `amount_per_pc money` · `supplied_by` CHECK in (`FACTORY`,`FORTUNEX`) (CMPT: FORTUNEX lines become the BOM) · `sort_order`

### mer.costing_internal_expense
[B][G] · `costing_id` · `expense_type` CHECK in (`FREIGHT`,`DUTY`,`TARIFF`,`FINANCE`,`COMMERCIAL`,`INSPECTION`,`TESTING`,`REBATE_RESERVE`,`OTHER`) · `basis` CHECK in (`PER_PC`,`PCT_OF_SALE`,`LUMP_SUM`) · `rate` · `amount_per_pc` · `remarks`
*Permission `mer.costing.internal_expense.read` is required to see this table; it is never printed on factory documents.*

### mer.ta_template / mer.ta_template_task / mer.ta_plan / mer.ta_task
As v0.9, with these changes:
- `ta_template` gains `stage` (`SAMPLING`,`BULK`), `buyer_party_id` (buyer-wise, decision 18 Nov), `fabric_type`, `order_type`, `total_days` (77 / 92 / 90 / 75 / 100 / 120 / 45).
- `ta_task` gains `owner_role` and `alert_rule_code` (links to the timed rules R01–R41).
- Plans are created per sale order (bulk) and later per style (sampling, M3).

---

## 7.8 Schema `core` — SOP approval engine — *implemented (Sprint 1)*

Implements the ERP Entry SOP approvals of the Order Life Cycle (R01–R05, **R41**: MER-03, MER-05/MGT-02, AUD-01, MER-08, MGT-03, MGT-04, MER-11) as one generic engine. Business modules never write these tables directly: they call `fortunex.platform.approvals.services` and receive the final outcome through a registered **subject handler**, inside the same transaction.

**Flow.** `submit` picks the policy → copies its steps into the request (later policy edits never change a running request) → activates step 1 (resolve approvers, compute `due_at` / `escalate_at`). `approve` on the last step completes the request; `reject` (final) and `return` (back to the maker for correction; a resubmission is a new request) end it at once; the maker may `cancel` while pending. A scheduled job sends the reminder at `due_at` and escalates at `escalate_at`, adding the escalation approvers to the step.

**Deadlines (business days).** The submission's business day is today if it is a working day before the day end, otherwise the next working day. `due_at` = day end of (that day + `due_business_days`); `0` = the SOP "Day 1 / Day 2" rule, approve on the day of entry. `escalate_at` = day end of (due day + `escalate_after_business_days`); `1` = "if still pending next day → Management".

**Rules enforced.** Maker ≠ checker (the requester is never an approver, also not through escalation) · with `require_distinct_approvers` one person cannot decide two steps of the same request · at most one pending request per document · reject and return need a comment · decisions carry the request `row_version` (stale screen → 409) · approvers are resolved once, at step activation, and stored, so "who could approve" is auditable · every approver must be active and have access to the request's company.

### core.approval_policy
[B][G][A]
| Column | Type | Rules |
|---|---|---|
| code | code | UNIQUE (group_id, code), e.g. `SALE_ORDER`, `ORDER_COSTING` |
| name | name | |
| doc_type | code | `SALE_ORDER`, `ORDER_COSTING`, `BOM`, `RMPO`, `FACTORY_ALLOCATION`, `SALES_CONTRACT`, `SALE_ORDER_REVISION`, `SALES_CONTRACT_REVISION`, `CONTAINER_COSTING`, `PARTY`, `PAYMENT` … |
| condition | jsonb | Matched against the request `attributes`: every key must equal (or, for a list, be one of) the value, e.g. `{"order_type":"CMPT"}`; `{}` = always |
| priority | smallint | Highest matching active policy wins; UNIQUE (group_id, doc_type, priority) WHERE is_active |
| calendar_location_id | FK core.location NULL | Whose weekend, holidays and time zone count (Dhaka for most approvals); NULL = Sat–Sun, group holidays, company time zone |
| require_distinct_approvers | bool | default true |
| description | text | |

### core.approval_policy_step
[B][G] · `policy_id FK` · `step_no smallint` (1…) · `name` · `approver_type` CHECK in (`ROLE`,`USER`) · `approver_roles varchar(30)[]` (any of, e.g. `{BUSINESS_HEAD,MERCH_MANAGER}`) · `approver_scope` CHECK in (`BUSINESS_TEAM`,`COMPANY`,`GROUP`) · `approver_user_id FK NULL` · `due_business_days smallint` 0–30 · `escalate_to_roles varchar(30)[]` · `escalate_to_user_id FK NULL` · `escalate_scope` · `escalate_after_business_days smallint` 0–30 · UNIQUE (policy_id, step_no) · CHECK ROLE ⇒ roles not empty, USER ⇒ user set.
*Role codes are those of `adm.role` (§7.5). Users holding a role are found through the `ApproverDirectory` port, which the Role & Data Scope module provides; `USER` steps work without it.*

### core.approval_request
[B][C] · `policy_id FK` · `policy_code` (snapshot) · `doc_type` · `subject_type varchar(60)` (registered, e.g. `mer.sale_order`) · `subject_id uuid` · `subject_ref varchar(60)` (document number) · `subject_title varchar(300)` · `subject_path varchar(300)` (web route of the document) · `attributes jsonb` (business_team_id, order_type, amount … used by conditions and approver scope) · `status` CHECK in (`PENDING`,`APPROVED`,`REJECTED`,`RETURNED`,`CANCELLED`) · `current_step_no` · `requested_by FK adm.user` · `requested_at` · `completed_at` · `time_zone` (calendar snapshot)
UNIQUE (subject_type, subject_id) WHERE status = 'PENDING' · INDEX (company_id, status, requested_at DESC) · INDEX (requested_by, status) · CHECK completed_at set ⇔ status ≠ PENDING.

### core.approval_step
[B][C] · `request_id FK` · `step_no` · `name` · approver/escalation definition copied from the policy step · `status` CHECK in (`WAITING`,`PENDING`,`APPROVED`,`REJECTED`,`RETURNED`,`CANCELLED`) · `activated_at` · `due_at` · `escalate_at` · `reminded_at` · `escalated_at` · `decided_by FK NULL` · `decided_at` · `decision_comment`
UNIQUE (request_id, step_no) · INDEX (status, due_at) and (status, escalate_at) for the deadline job.

### core.approval_step_approver
[B][C] · `step_id FK` · `user_id FK` · `source` CHECK in (`ASSIGNED`,`ESCALATION`) · UNIQUE (step_id, user_id) · INDEX (user_id, step_id) — "waiting for me".

### core.approval_action  (timeline, append-only)
[B][C] · `request_id FK` · `step_id FK NULL` · `action` CHECK in (`SUBMITTED`,`APPROVED`,`REJECTED`,`RETURNED`,`CANCELLED`,`REMINDED`,`ESCALATED`,`ESCALATION_FAILED`) · `actor_id FK NULL` (NULL = system job) · `comment` · `occurred_at`. UPDATE and DELETE are refused by trigger.

**Deadline job:** `manage.py process_approval_deadlines`, Container Apps job every 15 minutes (owner role, one transaction per step, `SKIP LOCKED`). **Events** (in-process, published inside the transaction): `ApprovalStepActivated`, `ApprovalReminderDue`, `ApprovalEscalated`, `ApprovalCompleted`. The notification framework (§7.17) subscribes to them.

**Seed (from the ERP Entry SOP, `manage.py seed_approval_policies`):** SALE_ORDER 1: BH/MM (team) · ORDER_COSTING 1: BH/MM, 2: MANAGEMENT · BOM 1: INTERNAL_AUDIT, 2: BH/MM · RMPO 1: BH/MM · FACTORY_ALLOCATION 1: MANAGEMENT · SALES_CONTRACT (GMPO) 1: MANAGEMENT · SALE_ORDER_REVISION / SALES_CONTRACT_REVISION 1: MANAGEMENT · CONTAINER_COSTING 1: COMMERCIAL_HEAD (HOD), 2: MANAGEMENT · PARTY 1: COMMERCIAL_HEAD · PAYMENT 1: ACCOUNTS_HEAD, 2: MANAGEMENT. All due Day 0 (approve on the day of entry), escalate to MANAGEMENT after 1 business day; MANAGEMENT steps escalate to nobody.

---

## 7.9 Schema `src` — Factory allocation, Sales Contract, CBD

### src.factory_profile
[B][G][X] · `party_id UNIQUE` (role FACTORY) · `factory_type` (`MANUFACTURER`,`SUBCONTRACTOR`,`SAMPLING_UNIT`) · `capabilities varchar(30)[]` (`KNIT`,`WOVEN`,`DENIM`,`SWEATER`,`WASH`…) · `monthly_capacity_pcs` · `location_area` (Savar, Gazipur, CEPZ…) · `approval_status` (`PENDING`,`APPROVED`,`CONDITIONAL`,`SUSPENDED`) · `is_sister_concern bool` (Simba)

### src.factory_allocation
[B][C] · `sale_order_style_id` · `order_delivery_id NULL` (NULL = whole style) · `factory_id` · `allocated_qty qty` · `proposed_by` (Team Leader) · `status` (`PROPOSED`,`APPROVED`,`REJECTED`,`CANCELLED`) · `approval_request_id`
*SC lines can only be created for an approved allocation (factory + style).*

### src.sales_contract  (Sales Contract / GMPO — aggregate root)
[B][C][SD][X][R]
| Column | Type | Rules |
|---|---|---|
| sc_no | varchar(40) | master SC no. from group series; UNIQUE (group_id, sc_no) |
| legacy_refs | varchar(40)[] | e.g. `PPO/26-27/156` from Mozart/BK |
| factory_id | uuid FK core.party | role FACTORY, profile approved |
| customer_id | uuid FK core.party | the buyer the goods are for |
| business_team_id | uuid FK | |
| order_type | varchar(5) | `FOB`,`CMPT` |
| price_basis | code FK core.price_term | factory price basis (`FOB` normally; `DDP` where the factory delivers) |
| is_projection | bool | SC raised on projection (#35) |
| currency | char(3) | |
| payment_term_id | uuid FK | factory term |
| factory_bank_account_ids | uuid[] | up to two (Arvind case) |
| ship_mode, destination | | default for lines |
| total_qty, total_factory_value | | maintained |
| status | varchar(15) | `DRAFT → SUBMITTED → APPROVED → ISSUED → IN_PRODUCTION → COMPLETED → CLOSED`; `REVISING`; `CANCELLED` |
| issued_at | timestamptz | printed PDF carries `Rev n` + `revision_date` |

### src.sales_contract_revision
[B][C] · `sales_contract_id` · `revision_no` · `revision_date` · `snapshot jsonb` · `diff jsonb` · `reason` · `trigger` (`BUYER_PO_REVISION`,`ACTUAL_PI_REVISION`,`PRICE`,`QTY`,`DATE`,`OTHER`) · `approval_request_id` · UNIQUE (sales_contract_id, revision_no)

### src.sc_line
[B][C]
| Column | Type | Rules |
|---|---|---|
| sales_contract_id | uuid FK | |
| line_no | smallint | |
| sale_order_style_id | uuid FK NULL | NULL only on projection SC |
| style_id | uuid FK | |
| order_delivery_id | uuid FK NULL | buyer PO / delivery; NULL on projection |
| qty | qty | CHECK > 0 |
| factory_unit_price | money | CHECK ≥ 0 |
| line_value | money | GENERATED |
| ex_factory_date | date | |
| status | varchar(10) | `ACTIVE`,`CANCELLED` |
| mapped_from_line_id | uuid FK NULL | projection line this firm line consumes |

**Rules:** Σ qty of active SC lines per delivery ≤ delivery qty × (1 + buyer tolerance); the SC's company must equal the sale order's company; the projection balance = projected qty − Σ mapped firm qty (report).

### src.cbd  (cost breakdown per SC)
[B][C][R] · `sales_contract_id UNIQUE` · `cbd_no` (= sc_no unless overridden) · `status` (`DRAFT`,`CHECKED`,`REVISED`) · `checked_by` (Commercial) · `checked_at`

### src.cbd_line
[B][C] · `cbd_id` · `style_id` · `sale_order_style_id` · `qty` · `sale_price` · `factory_price` · `material_cost` · `freight_reserve_pc` · `duty_reserve_pc` · `tariff_reserve_pc` · `finance_reserve_pc` · `other_reserve_pc` · `margin_pc` (maintained) · `source_costing_id`
*Created from the approved order costing when the SC is drafted. The freight reserve is what container costing (M2) compares against.*

---

## 7.10 Reporting (MVP)

`rpt.mv_contract_summary` (materialized, refreshed every 15 min and on SC approval). It reproduces the existing Contract Summary workbook so it can be retired:
- **Grain:** entity, buyer, factory, SC no, SC date, order type, SC qty/value, shipped qty/value (from M2; until then from migrated history), open qty/value, fulfilment %, status, SC month.
- **Views on top:** entity pivot, buyer order book, factory allocation, data-quality flags (SC without factory, line without delivery date).
- **Also in the MVP:** `rpt.v_open_approvals` (pending and escalated by approver) and `rpt.v_ta_delays`.

---

## 7.11 Migration staging (schema `mig`)

| Table | Content |
|---|---|
| mig.party_raw | party master workbooks, Mozart party export |
| mig.payment_term_map | 38 strings → structured terms (filled by Commercial / Accounts) |
| mig.color_raw, mig.size_raw, mig.season_raw | quick-setup masters |
| mig.sc_raw | Contract Summary (3,083 lines) + SC SL registers |
| mig.mozart_sale_order_raw / mig.mozart_costing_raw | Mozart exports for open orders |

Each row has `batch_id`, `row_no`, `raw jsonb`, `status` (`NEW`,`VALID`,`ERROR`,`LOADED`) and `errors jsonb`. Loaded rows create `core.external_ref`. Staging data is purged 90 days after cut-over sign-off.

---

## 7.12 Cross-module FKs (documented exceptions)

| From | To | Why |
|---|---|---|
| src.factory_allocation, src.sc_line → mer.sale_order_style, mer.order_delivery | The SC is always for a sale order delivery |
| src.cbd_line → mer.costing | CBD values come from the approved costing |
| every module → core.*, adm.user | Shared kernel |

No FK from `mer` to `src`. Merchandising learns SC approval through the `src.SalesContractApproved` event (e.g. to update `total_factory_value`).

---

## 7.13 MVP ERD

```mermaid
erDiagram
    TENANT_GROUP ||--o{ COMPANY : owns
    COMPANY ||--o{ LOCATION : has
    COMPANY ||--o{ COMPANY_BANK_ACCOUNT : holds
    TENANT_GROUP ||--o{ BUSINESS_TEAM : has
    BUSINESS_TEAM ||--o{ BUSINESS_TEAM_MEMBER : includes
    USER ||--o{ BUSINESS_TEAM_MEMBER : "is"
    USER ||--o{ USER_ROLE : holds
    ROLE ||--o{ USER_ROLE : assigned
    USER ||--o{ DATA_SCOPE : "limited by"

    PARTY ||--o{ PARTY_ROLE : plays
    PARTY ||--o{ PARTY_COMPANY : "trades with"
    COMPANY ||--o{ PARTY_COMPANY : links
    PARTY ||--o{ PARTY_ADDRESS : has
    PAYMENT_TERM ||--o{ PARTY : "default"
    PARTY ||--o| FACTORY_PROFILE : "if factory"
    SIZE_RANGE ||--o{ SIZE : contains
    HS_CODE ||--o{ STYLE_HS_CODE : "applies"

    PARTY ||--o{ STYLE : "customer of"
    BUSINESS_TEAM ||--o{ STYLE : owns
    SEASON ||--o{ STYLE : groups
    STYLE ||--o{ STYLE_COLOR : has
    COLOR ||--o{ STYLE_COLOR : "library"
    STYLE ||--o{ STYLE_HS_CODE : "by destination"

    PARTY ||--o{ SALE_ORDER : places
    COMPANY ||--o{ SALE_ORDER : "sells via"
    SALE_ORDER ||--o{ SALE_ORDER_REVISION : history
    SALE_ORDER ||--o{ SALE_ORDER_STYLE : contains
    STYLE ||--o{ SALE_ORDER_STYLE : "ordered as"
    SALE_ORDER_STYLE ||--o{ ORDER_DELIVERY : "PO / channel / date"
    ORDER_DELIVERY ||--o{ ORDER_PACK : packs
    ORDER_PACK ||--o{ ORDER_PACK_RATIO : ratios
    ORDER_DELIVERY ||--o{ ORDER_LINE_BREAKDOWN : "color x size"
    STYLE_COLOR ||--o{ ORDER_LINE_BREAKDOWN : color
    SIZE ||--o{ ORDER_LINE_BREAKDOWN : size

    STYLE ||--o{ COSTING : costed
    COSTING ||--o{ COSTING_LINE : lines
    COSTING ||--o{ COSTING_INTERNAL_EXPENSE : reserves
    COSTING ||--o{ SALE_ORDER_STYLE : "approved price"

    SALE_ORDER_STYLE ||--o{ FACTORY_ALLOCATION : allocated
    PARTY ||--o{ SALES_CONTRACT : "factory"
    SALES_CONTRACT ||--o{ SALES_CONTRACT_REVISION : "Rev n"
    SALES_CONTRACT ||--o{ SC_LINE : contains
    ORDER_DELIVERY ||--o{ SC_LINE : "factory qty & price"
    SALES_CONTRACT ||--|| CBD : "cost breakdown"
    CBD ||--o{ CBD_LINE : "per style"

    TA_TEMPLATE ||--o{ TA_TEMPLATE_TASK : defines
    SALE_ORDER ||--o{ TA_PLAN : "tracked by"
    TA_PLAN ||--o{ TA_TASK : contains

    APPROVAL_POLICY ||--o{ APPROVAL_REQUEST : governs
    APPROVAL_REQUEST ||--o{ APPROVAL_STEP : steps
```

`AUDIT_LOG`, `ATTACHMENT`, `OUTBOX_EVENT`, `NOTIFICATION` and `EXTERNAL_REF` are polymorphic and connect to every business table.

**Table count (MVP):** core 44 · adm 11 · audit 2 · mer 17 · src 7 · mig 8 → **89 tables** + 3 reporting views.

---

## 7.14 Row-Level Security, indexes, partitions

* **RLS:**
  - `[C]` tables: `company_id = ANY(app.company_ids)`.
  - `[G]` tables: `group_id = app.group_id`.
  - Business-team and customer scopes are enforced in the application query layer and covered by permission tests.
  - DB roles: `fx_migrator` (owner of all tables; runs migrations and jobs; exempt from RLS because RLS is enabled but not forced, the only option on Azure where BYPASSRLS cannot be granted) and `fx_app` (API login; owns nothing, no BYPASSRLS; audit schema SELECT/INSERT only). Created by `manage.py bootstrap_db_roles`. A read-only reporting role arrives with the read replica (W4).
  - Audit log: rows are inserted in the business transaction and sealed into a per-company SHA-256 hash chain by a job every minute (`audit.seal()`), so writers never queue on a chain lock; `audit.verify_chain()` runs nightly.
* **Key indexes:**

| Table | Index | Serves |
|---|---|---|
| party | trigram on `name` | lookups and duplicate check |
| style | trigram on `style_no`; `(business_team_id, season_id)` | style search, team filters |
| sale_order | `(company_id, status, order_date DESC)`; `(business_team_id, status)`; `(customer_id, season_id)` | order lists |
| order_delivery | `(company_id, ex_factory_date) WHERE status IN ('OPEN','PARTIAL')`; `(buyer_po_no)` | shipment plan, PO search |
| sales_contract | `(group_id, sc_no)`; `(factory_id, status)`; `(customer_id, status)` | SC lookups |
| sc_line | `(order_delivery_id)`; `(sale_order_style_id)` | allocation check |
| approval_step_approver / approval_step | `(user_id, step_id)`; `(status, due_at)`, `(status, escalate_at)` | "waiting for me", deadline job |
| notification | `(recipient_id, created_at DESC)`; `(recipient_id) WHERE read_at IS NULL`; `(created_at)` | bell, inbox, unread count, retention |
| notification_delivery | `(next_attempt_at) WHERE status = 'PENDING'`; `(status, created_at DESC)` | e-mail dispatch job, delivery log |
| ta_task | `(company_id, status, COALESCE(revised_date, planned_date))` | delay report |

* **Partitions:** audit log monthly, outbox daily; `order_line_breakdown` and `order_pack_ratio` are unpartitioned until 50M rows (≈ 10M pcs/yr gives ~1–2M breakdown rows/yr).

---

## 7.15 Seed data

| Data | Source |
|---|---|
| Companies FX, HL, RG, IG, DTL (+ AR, FUS inactive until confirmed); Dhaka liaison location | Group COA entity profiles |
| Business teams and members | users_roles_and_approvals FINAL + employee sections (controlled names) |
| Roles, permissions, approval policies | ERP Entry SOP |
| Business rules (44 keys) | Fortunex_Business_Rules.xlsx |
| Parties (~180 after de-duplication) with short codes | party master FINAL + Mozart export |
| Payment terms (38 → structured) | payment terms.xlsx + mapping by Accounts |
| Seasons, ~600 colours, ~670 size rows, UoM, garment types, categories | 07-Quick-Setup-Masters_Fortunex_FILLED.xlsx |
| HS codes / duty | HS CODE & DUTY %.xlsx + broker list |
| T&A templates (buyer-wise; 77/92 sampling; 90/75/100/120/45 bulk) | Fortunex_Critical_Path_TNA + team templates |
| Open SCs (519 active lines) and open sale orders | Contract Summary + Mozart export |
| Currencies, countries, UN/LOCODE ports | ISO / UN |

---

## 7.16 Questions to settle before build (week 1)

1. Functional currency and financial-year start for each entity (USD and April assumed).
2. Is **Hopelink** a selling entity in the MVP? Are Arion Inc and Fortunex USA Corp in scope?
3. Buyer over/under-shipment tolerance per buyer (needed for the SC-line rule).
4. Who is "Management" for each approval (named directors), and who approves new parties?
5. Is the SC serial (2601…) group-wide in every year, and does each entity keep its own prefix (`FL`, `IG`; what do HL, RG and DTL use)?
6. Pilot business team for cut-over (recommendation in the roadmap).
7. Can BlueKaktus provide a full export of styles, sale orders, costings and SCs with attachments, and when?

---

## 7.17 Schema `core` — notifications — *implemented (Sprint 1)*

Generic in-app and e-mail notifications for every module ([guide](../modules/notification-framework.md)). Producers call `fortunex.platform.notifications.services.notify` inside their own transaction, usually from an event subscriber, so a notification exists exactly when the business change commits. E-mail is an outbox: a `PENDING` delivery row is written with the notification and a job sends it later. No AI columns: notifications are written by the system from events, never drafted by AI (see the guide, §1).

### core.notification
[B][G], **no audit** (high-volume, derived from audited events) · `company_id FK core.company NULL` (the company of the record; NULL = group-wide) · `recipient_id FK adm.user` · `type_code varchar(80)` (registered type, `module.event`, e.g. `approvals.step_waiting`; CHECK format) · `category` CHECK in (`APPROVAL`,`AI`,`SYSTEM`) · `title varchar(200)` (CHECK not blank) · `body varchar(2000)` · `link varchar(500)` (web-app path; CHECK empty, or starts with `/` and not `//`) · `subject_type varchar(60)` · `subject_id uuid NULL` · `dedupe_key varchar(200)` · `read_at timestamptz NULL`
UNIQUE (recipient_id, dedupe_key) — the same event twice gives one notification · INDEX (recipient_id, created_at DESC) · partial INDEX (recipient_id) WHERE read_at IS NULL · INDEX (created_at).

### core.notification_delivery  (e-mail outbox)
[B][G], no audit · `notification_id FK CASCADE` · `channel` CHECK in (`EMAIL`) · `address varchar(254)` (snapshot) · `status` CHECK in (`PENDING`,`SENT`,`FAILED`,`SKIPPED`) · `attempts smallint` · `next_attempt_at` · `last_attempt_at` · `sent_at` · `last_error varchar(300)`
UNIQUE (notification_id, channel) · CHECK status = `SENT` ⇒ sent_at set · partial INDEX (next_attempt_at) WHERE status = 'PENDING' · INDEX (status, created_at DESC).

### core.notification_preference
[B][G] · `user_id FK adm.user` · `type_code` · `channel` CHECK in (`EMAIL`) · `enabled bool` · UNIQUE (user_id, type_code, channel). No row = the type's default. Types marked *mandatory* (approval escalation) cannot be switched off; the service refuses it.

**RLS.** `notification`: INSERT within the group and a visible company (or NULL); SELECT only by the recipient, or by the user who created it (so the producer can read back what it inserted), and only while the company is visible; UPDATE (mark read) only by the recipient; no DELETE policy (retention runs as the owner role). `notification_preference`: SELECT group-wide (producers read recipients' choices), INSERT/UPDATE only for the user's own rows. `notification_delivery`: group RLS; only the owner-role job sends.

**Jobs.** `manage.py dispatch_notifications`, every minute (owner role): claims due deliveries with `SKIP LOCKED`, one transaction each, sends through Microsoft Graph `sendMail` from the shared mailbox (`NOTIFY_MAILBOX`, managed identity with `Mail.Send` limited by an Exchange application access policy). Retries after 1, 5, 15, 60, 240 minutes (Graph `Retry-After` honoured up to 6 h); `FAILED` after 6 attempts or on a permanent refusal; `SKIPPED` when the recipient is inactive or has no address. `manage.py purge_notifications`, nightly: read notifications after 180 days, unread after 365 days, finished deliveries after 90 days; a notification with a pending delivery is kept.


## 7.18 Schema `core` — documents and intake — *implemented (Sprint 1)*

Every file that enters Fortunex ERP — uploaded, mailed to an intake mailbox, or found inside a ZIP or e-mail — becomes a version of a document ([guide](../modules/document-intake.md)). Files are kept **content-addressed** in private Blob storage (`sha256/ab/<sha256>`) and processed by a PostgreSQL queue: malware scan → unpack (ZIP, `.eml`, `.msg`) or read (text, cells, OCR) → classify. Nothing is opened, read or downloaded before the scan says CLEAN.

### core.document_type
[B][G] · `code varchar(40)` (CHECK `^[A-Z][A-Z0-9_]*$`) · `name varchar(100)` · `description varchar(300)` · `auto_detect bool` (only the classifier's codes may be true) · `is_active bool` · `sort_order smallint`
UNIQUE (group_id, code). Seeded by `seed_document_types`: Buyer PO, Sales order Excel, Cost sheet, Tech pack, Packing instruction, Factory invoice, Shipment advice, Commercial document, Quality report, Signed contract, Other.

### core.stored_file  (content, shared by hash within the group)
[B][G] · `sha256 char(64)` (CHECK lower-case hex) · `size_bytes bigint` (CHECK > 0) · `kind` CHECK in (`PDF`,`XLSX`,`XLS`,`DOCX`,`DOC`,`CSV`,`RTF`,`ZIP`,`EML`,`MSG`,`IMAGE`) · `content_type` · `storage_key` · `scan_status` CHECK in (`PENDING`,`CLEAN`,`INFECTED`,`ERROR`) · `scan_engine` · `scan_detail` · `scanned_at` (CHECK set unless PENDING) · `text_status` CHECK in (`PENDING`,`DONE`,`NEEDS_OCR`,`NONE`,`FAILED`) · `text_key` (`derived/<sha256>/text.v1.json`) · `page_count`, `sheet_count`, `char_count`, `ocr_pages` · `read_notes jsonb`
UNIQUE (group_id, sha256). The same bytes received by two companies of the group are stored, scanned and read once. No file name or owner here: those are company data and live on the version.

### core.document
[B][C][AI] · `title varchar(200)` · `doc_type_id FK core.document_type NULL` · `type_source` CHECK in (``,`RULES`,`AI`,`USER`) · `type_confidence numeric(5,2)` (0–100) · `status` CHECK in (`ACTIVE`,`ARCHIVED`) · `subject_type varchar(60)`, `subject_id uuid` (the record it belongs to, e.g. a Sale Order; both or neither) · `current_version_id FK core.document_version NULL` · `version_count` · `references jsonb` (`["PO:4501234567", …]` of the current version)
AI provenance (`AIProvenanceMixin`, ADR-0002): `ai_generated`, `ai_confidence`, `ai_reviewed_by`, `ai_reviewed_at`, `ai_draft_id` with CHECKs: all empty unless AI-generated; reviewer and time together; confidence 0–100.
INDEX (company_id, created_at DESC) · (company_id, doc_type_id) · (subject_type, subject_id) · partial (company_id) WHERE ai_generated · GIN (references).

### core.document_version
[B][C] · `document_id FK PROTECT` · `version_no` (UNIQUE per document, CHECK ≥ 1) · `file_id FK core.stored_file PROTECT` · `sha256` · `original_name varchar(200)` (cleaned: no path, no control characters) · `size_bytes` · `kind` · `source` CHECK in (`UPLOAD`,`EMAIL`,`ARCHIVE`,`API`) · `parent_id FK self NULL` (the ZIP or e-mail it came out of) · `comment varchar(500)` · `status` CHECK in (`RECEIVED`,`SCANNING`,`PROCESSING`,`READY`,`NEEDS_REVIEW`,`UNPACKED`,`INFECTED`,`FAILED`) · `status_reason` · `detected_type`, `detected_confidence` · `classification jsonb` (rules version, candidates with scores and reasons) · `references jsonb` · `possible_duplicate_of_id FK self NULL` · `processed_at`
INDEX (company_id, sha256) — exact duplicates · (document_id, version_no DESC) · (company_id, status) · GIN (references) — possible duplicates.

### core.intake_batch / core.intake_item  (what arrived, and what became of it)
**intake_batch** [B][C], no audit · `source` · `reference varchar(300)` (Internet message id of an e-mail; partial UNIQUE (company_id, source, reference) WHERE reference ≠ '' so an e-mail is taken in once) · `mailbox`, `sender`, `subject` (context only, never instructions) · `received_at` · `file_count`, `accepted_count`, `duplicate_count`, `rejected_count`.
**intake_item** [B][C], no audit · `batch_id FK CASCADE` · `parent_id FK self` (a member of an archive) · `original_name` · `size_bytes` · `sha256` · `outcome` CHECK in (`ACCEPTED`,`DUPLICATE`,`REJECTED`) · `reason_code` (stable, e.g. `file_type_not_allowed`, `file_content_mismatch`, `file_encrypted`, `archive_bomb`) · `reason` · `version_id FK NULL` (CHECK set iff ACCEPTED) · `duplicate_of_id FK NULL` (CHECK set iff DUPLICATE).

### core.document_job  (processing queue)
[B][C], no audit · `version_id FK CASCADE` · `stage` CHECK in (`SCAN`,`UNPACK`,`READ`,`CLASSIFY`) · `status` CHECK in (`PENDING`,`RUNNING`,`DONE`,`FAILED`) · `attempts` · `next_attempt_at` · `lease_until` (CHECK set iff RUNNING) · `started_at` · `finished_at` · `last_error varchar(300)`
UNIQUE (version_id, stage) — a stage is queued once, so re-running is harmless · partial INDEX (next_attempt_at) WHERE status = 'PENDING' · partial INDEX (lease_until) WHERE status = 'RUNNING'.

### core.document_mailbox
[B], owner-only · `mailbox varchar(254)` UNIQUE · `company_id FK` · `delta_link text` (Graph delta cursor) · `last_polled_at` · `last_error`.

**RLS.** Company RLS on `document`, `document_version`, `intake_batch`, `intake_item`, `document_job`; group RLS on `document_type` and `stored_file`; `document_mailbox` has RLS enabled and **no policy** (only the owner-role job reads it). The services also filter by the user's companies, so the rule holds under any role.

**Jobs.** `manage.py process_documents` every minute (owner role; keeps polling for 55 s): claims due jobs with `SKIP LOCKED` and a 15-minute lease, does the slow work (download, scan, unpack, read, OCR) **outside** a transaction, then records the result in one short transaction after re-checking the lease. Retries after 1, 5, 15, 60, 240 minutes; `FAILED` after 6 attempts (fail-safe: an unscanned file is never served). A pending Defender verdict is polled every minute for up to 30 minutes. `manage.py poll_document_mailboxes` every 5 minutes (Graph delta query, `Mail.Read` limited by an application access policy). **Events**: `DocumentVersionProcessed`, `DocumentVersionBlocked` — the notification framework (§7.17) tells the uploader when a document needs review or was refused.

## 7.19 Schema `ai` — AI Platform Core — *implemented (Sprint 1)*

A processed document version becomes one or more **drafts**; a draft becomes a business record only in the transaction of a person's approval decision ([guide](../modules/ai-platform-core.md)).

### ai.company_setting / ai.automation_policy
**company_setting** [B][C] · `ai_enabled bool` (kill switch) · `monthly_budget_usd numeric NULL` (CHECK ≥ 0) — UNIQUE (company_id). No row = on, default budget.
**automation_policy** [B][C] · `doc_type varchar(40)` · `level` CHECK in (`L0`,`L2`) · `green_threshold`, `amber_threshold` (CHECK 1 ≤ amber < green ≤ 100) · `note` — UNIQUE (company_id, doc_type). The database has no value for automatic posting.

### ai.prompt / ai.prompt_version
**prompt** [B][G] · `key` (e.g. `docintel.extract.BUYER_ORDER`), UNIQUE (group_id, key).
**prompt_version** [B][G] · `prompt_id FK` · version number · `template` · `output_schema jsonb` · SHA-256 hash (CHECK hex) · `status` CHECK in (`DRAFT`,`TESTING`,`APPROVED`,`RETIRED`) · `eval_score` · `approved_by`, `approved_at` (CHECK set when APPROVED). Partial UNIQUE (prompt_id) WHERE status = 'APPROVED'.

### ai.extraction_run  (one reading of a document version; also the work queue)
[B][C], no audit · `document_id`, `version_id FK` · `trigger` CHECK in (`INTAKE`,`USER`) · `status` CHECK in (`QUEUED`,`RUNNING`,`DONE`,`NO_READER`,`SKIPPED`,`FAILED`) · `attempts`, `next_attempt_at`, `lease_until`, `started_at`, `finished_at` · `doc_type`, `type_source`, `classification_confidence`, `classification jsonb` · `engine` (`FIXED_READER`,`AI_MODEL`), `reader`, `buyer_format`, `schema_name`, `prompt_version_id FK NULL`, `model` · `checks jsonb`, `record_count` · `error_code`, `error_message`
Partial UNIQUE (version_id) WHERE status in (`QUEUED`,`RUNNING`): one open run per version · INDEX (status, next_attempt_at) · (company_id, created_at DESC) · (version_id, created_at DESC).

### ai.draft
[B][C] · `run_id`, `document_id`, `version_id FK` · `record_no` · `doc_type`, `schema_name`, `engine`, `reader`, `reference`, `title` · `extracted_payload jsonb` (as read, never changed) · `payload jsonb` (current) · `reader_checks`, `validation_issues`, `rule_results`, `matches jsonb` · `blocking bool` · `classification_confidence`, `confidence numeric`, `band` CHECK in (`GREEN`,`AMBER`,`RED`) · `status` CHECK in (`READY_FOR_REVIEW`,`PENDING_APPROVAL`,`SAVED`,`REJECTED`,`SUPERSEDED`), `status_reason` · `correction_count` · `reviewed_by/at`, `submitted_by/at`, `approval_request_id`, `decided_at` · `target_subject_type`, `saved_subject_id`, `saved_ref`, `saved_path` · `dedupe_key` (buyer and document number; empty when either is missing)
Partial UNIQUE (company_id, dedupe_key) WHERE status in (`PENDING_APPROVAL`,`SAVED`) and the key is not empty: one order is sent or saved once · INDEX for the open-draft lookup by key.
CHECK: `PENDING_APPROVAL` needs an approval request and a submitter; `SAVED` needs the saved record, its type and the decision time; `REJECTED` needs a reason.

### ai.extraction_field
[B][C], no audit · `draft_id FK CASCADE` · `path` (`lines.L002.sizes.M`) · `label`, `position`, `required` · `extracted_value`, `value jsonb` · `support`, `match_score NULL`, `rule_cap`, `confidence` (0–100) · `locator jsonb` (page, or sheet, row and column) · `corrected`, `corrected_by`, `corrected_at`.

### ai.invocation  (every model call)
[B][C], no audit · `run_id FK NULL` · `task` · `prompt_version_id FK` · `provider`, `model` · `input_tokens`, `output_tokens`, `cost_usd`, `latency_ms` · `outcome` CHECK in (`OK`,`ERROR`,`INVALID_OUTPUT`), `error_code` · `input_sha256`, `output_sha256` · `user_id`. Hashes only, never document text. Not partitioned yet: volume is a few thousand rows a month.

### core.rule_setting
[B][C] · `rule_code varchar` (CHECK e.g. `ORD-LINE-AMOUNT`) · `enabled` · `params jsonb` · `note` — UNIQUE (company_id, rule_code). Used by the Business Rules Engine for AI drafts and, later, for human entry.

**RLS.** Company RLS on every table except `ai.prompt` and `ai.prompt_version` (group RLS). `ai.invocation` has SELECT and INSERT policies only, so the API role cannot change or delete the call log.

**Jobs.** `manage.py process_ai_runs` every minute (owner role): claims a run with `SKIP LOCKED` and a 10-minute lease, classifies and extracts outside a transaction, writes the drafts in one short transaction. Retries after 1, 5 and 25 minutes; `FAILED` after 4 attempts, also when the worker itself stopped each time. **Events**: it listens to `DocumentVersionProcessed` and `DocumentTypeConfirmed`.
