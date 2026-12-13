# 3. Database Architecture & ERD

**Engine:** PostgreSQL 16+ (Azure Database for PostgreSQL Flexible Server), extensions: `pgcrypto`, `pg_trgm`, `btree_gist`, `pgvector`, `pg_partman`, `pg_stat_statements`.

## 3.1 Schemas

| Schema | Owner module | Contents |
|---|---|---|
| `core` | Platform | tenancy, reference data, party, item master, numbering, attachments, workflow, outbox |
| `adm` | Administration | users, roles, permissions, scopes, settings, import jobs |
| `audit` | Platform | audit_log (partitioned), access_log, ai_prompt_log |
| `hr` | HR | employees, attendance, leave, payroll |
| `pd` | Design & Product Development | buyer inquiry, style, tech pack, measurement chart, HS code, samples, development costing |
| `mer` | Merchandising | sale order (FOB/CMPT), packs & deliveries, order costing, BOM, RMPO, T&A, approvals, daily production |
| `src` | Sourcing | factory profile, compliance audits, factory allocation, sales contract / GMPO, CBD, scorecards |
| `qa` | Quality | AQL, defects, inspections, lab tests, certificates |
| `com` | Commercial & Logistics | shipment projection, container costing, shipments & gates, documents, bank submission, buyer LC (optional), ISF/AMS, DDP delivery, logistics cost bills |
| `fin` | Finance | COA, journals, AR/AP, bank, tax |
| `doc` | Document Automation | templates, generated docs, distribution |
| `ai` | AI Assistant | conversations, embeddings, tool registry |
| `rpt` | Reporting | materialized views, report definitions, snapshots |

## 3.2 Universal table conventions

Every **business table** includes:

| Column | Type | Purpose |
|---|---|---|
| `id` | `uuid` (UUIDv7) PK | time-ordered, globally unique, safe to expose |
| `company_id` | `uuid` NOT NULL FK → `core.company` | tenancy (RLS) |
| `branch_id` | `uuid` NULL FK → `core.branch` | operational unit (where applicable) |
| `doc_no` | `varchar(40)` | human number from numbering series (documents only), unique per company |
| `status` | `varchar(30)` | state-machine status, constrained by CHECK / lookup |
| `version` | `integer` NOT NULL default 1 | optimistic locking (`UPDATE … WHERE version = :v`) |
| `created_at`, `updated_at` | `timestamptz` | always UTC |
| `created_by`, `updated_by` | `uuid` FK → `adm.user` | |
| `is_deleted`, `deleted_at`, `deleted_by` | soft delete | legal documents are never hard-deleted |
| `ext` | `jsonb` default `'{}'` | custom fields (validated by `core.custom_field_def`) |

Data type standards:

| Kind | Type |
|---|---|
| Money | `numeric(18,4)` + `currency_code char(3)`; base-currency equivalent `numeric(18,4)` + `fx_rate numeric(18,8)` stored at transaction time |
| Quantity | `numeric(18,4)` + `uom_id` |
| Percent | `numeric(9,6)` |
| Dates without time (delivery, ex-factory) | `date` |
| Codes / enums | `varchar` + CHECK or FK to lookup table (no PostgreSQL ENUM types — hard to evolve) |
| Text search | `pg_trgm` GIN indexes on names, style no., PO no. |

Naming: `snake_case`, singular table names, FK `<entity>_id`, indexes `ix_<table>_<cols>`, unique `ux_…`, check `ck_…`.

## 3.3 Multi-tenancy & Row-Level Security

```
-- illustrative policy (not implementation code)
ALTER TABLE mer.buyer_order ENABLE ROW LEVEL SECURITY;
POLICY tenant_isolation USING (company_id = ANY (current_setting('app.company_ids')::uuid[]))
```

* App sets `app.company_ids`, `app.user_id` with `SET LOCAL` at start of each transaction.
* Branch / buyer / own-record scopes are enforced at the application layer (more dynamic); company isolation at the DB layer (non-negotiable).
* Composite indexes start with `company_id` on all high-volume tables.

## 3.4 Audit trail design

* `audit.audit_log` — **append-only**, partitioned **monthly** by `occurred_at`.
  Columns: `id, occurred_at, company_id, branch_id, user_id, impersonator_id, action (create/update/delete/approve/export/login…), entity_schema, entity_table, entity_id, doc_no, changes jsonb ({field: [old,new]}), reason, request_id, ip, user_agent, prev_hash, row_hash`.
* Written by the application unit-of-work in the **same transaction** as the change; DB triggers as a safety net on critical tables (`fin.journal_*`, `com.lc*`, `adm.user_role`).
* `row_hash = sha256(prev_hash || payload)` per company chain → tamper evidence; daily anchor hash stored in immutable Blob.
* DB role used by the app has `INSERT` only on audit tables — no `UPDATE/DELETE`.
* Retention: 10 years online-queryable (older partitions moved to archive tablespace / lakehouse).

## 3.5 Partitioning & scale

| Table | Strategy |
|---|---|
| `audit.audit_log`, `audit.access_log`, `ai.message` | Range by month (pg_partman) |
| `hr.attendance_log` | Range by month |
| `fin.journal_line` | Range by fiscal year |
| `core.outbox_event` | Range by day, dropped after 30 days once delivered |
| `mer.order_line_breakdown` | No partition initially; revisit at 50M rows (hash by company or range by year) |

Other scale measures: PgBouncer (transaction pooling), read replica for reports/AI, materialized views for dashboards, `pg_stat_statements` review monthly, autovacuum tuning on high-churn tables.

## 3.6 Backup, retention, archival

* PITR 35 days; geo-redundant backups; monthly restore drill to staging.
* Logical yearly archive of closed fiscal years to lakehouse (Parquet) for 20+ year retention.
* Blob documents: hot (≤1 yr) → cool (≤5 yrs) → archive tier; legal-hold capable.

## 3.7 Migration discipline

* Django migrations reviewed by DBA role; **expand → migrate → contract** pattern for zero-downtime changes (add nullable column → backfill in batches → enforce constraint → remove old in later release).
* No destructive migration in the same release that stops writing to a column.
* Large index builds `CONCURRENTLY`.

---

## 4. ERD

The ERD is split by domain. Shared entities (`COMPANY`, `BRANCH`, `PARTY`, `USER`) appear in several diagrams. Audit columns are omitted for readability.

### 4.1 Core, tenancy & identity

```mermaid
erDiagram
    TENANT_GROUP ||--o{ COMPANY : owns
    COMPANY ||--o{ BRANCH : has
    COMPANY ||--o{ DEPARTMENT : has
    COMPANY ||--o{ FISCAL_YEAR : defines
    FISCAL_YEAR ||--o{ FISCAL_PERIOD : contains
    COMPANY }o--|| CURRENCY : "base currency"
    CURRENCY ||--o{ EXCHANGE_RATE : "rated on date"

    USER ||--o{ USER_COMPANY_ACCESS : granted
    COMPANY ||--o{ USER_COMPANY_ACCESS : "for"
    USER ||--o{ USER_ROLE : has
    ROLE ||--o{ USER_ROLE : assigned
    ROLE ||--o{ ROLE_PERMISSION : includes
    PERMISSION ||--o{ ROLE_PERMISSION : in
    USER ||--o{ DATA_SCOPE : "limited by"

    PARTY ||--o{ PARTY_ROLE : plays
    PARTY ||--o{ PARTY_ADDRESS : has
    PARTY ||--o{ PARTY_CONTACT : has
    PARTY ||--o{ PARTY_BANK_ACCOUNT : has
    COMPANY ||--o{ PARTY : "maintains"

    ITEM_CATEGORY ||--o{ ITEM : classifies
    ITEM }o--|| UOM : "base uom"
    UOM ||--o{ UOM_CONVERSION : converts

    NUMBERING_SERIES }o--|| COMPANY : "per company/branch/doc type/FY"
    ATTACHMENT }o--|| COMPANY : scoped

    COMPANY {
        uuid id PK
        string code
        string legal_name
        string base_currency
        string country
    }
    BRANCH {
        uuid id PK
        uuid company_id FK
        string code
        string name
        string timezone
    }
    USER {
        uuid id PK
        string entra_object_id UK
        string email
        string display_name
        bool is_active
    }
    PARTY {
        uuid id PK
        uuid company_id FK
        string code
        string name
        string party_type
        string country
    }
    PARTY_ROLE {
        uuid id PK
        uuid party_id FK
        string role "BUYER|BRAND|SUPPLIER|MILL|FORWARDER|BANK|AGENT"
    }
    ITEM {
        uuid id PK
        string code
        string name
        uuid category_id FK
        jsonb specs "composition, gsm, width, ..."
    }
    NUMBERING_SERIES {
        uuid id PK
        string doc_type
        string prefix
        int next_value
        uuid fiscal_year_id
        bool gap_free
    }
    ATTACHMENT {
        uuid id PK
        string entity_type
        uuid entity_id
        string blob_path
        string sha256
        int file_version
    }
```

**Why one `PARTY` table:** a company can be both a supplier and a buyer, a bank can also be a vendor. Roles avoid duplicate master data — a frequent ERP failure in 10+ year systems.

### 4.2 Product Development & Merchandising

```mermaid
erDiagram
    PARTY ||--o{ BUYER_INQUIRY : "buyer of"
    BUYER_INQUIRY ||--o{ STYLE : "originates"
    SEASON ||--o{ STYLE : groups
    STYLE ||--o{ TECH_PACK_VERSION : "versioned"
    STYLE ||--o{ MEASUREMENT_POM : "measurement chart"
    STYLE ||--o{ STYLE_COLOR : offers
    STYLE ||--o{ STYLE_HS_CODE : "HS code, duty by destination"
    STYLE ||--o{ SAMPLE_REQUEST : "sampled via"
    SAMPLE_REQUEST ||--o{ SAMPLE_DISPATCH : "AWB"
    SAMPLE_REQUEST ||--o{ SAMPLE_COMMENT : "buyer feedback"
    STYLE ||--o{ STYLE_BUYER_SELECTION : "offered to buyers"
    STYLE ||--o{ COSTING : "development + order costing"
    COSTING ||--o{ COSTING_LINE : "fabric, trims, CM/CMPT, wash, test"
    COSTING ||--o{ COSTING_INTERNAL_EXPENSE : "freight, duty, finance reserves"

    PARTY ||--o{ SALE_ORDER : places
    SALE_ORDER ||--o{ SALE_ORDER_REVISION : "revised as"
    SALE_ORDER ||--o{ SALE_ORDER_STYLE : contains
    STYLE ||--o{ SALE_ORDER_STYLE : ordered
    COSTING ||--o| SALE_ORDER_STYLE : "priced by"
    SALE_ORDER_STYLE ||--o{ ORDER_DELIVERY : "delivery / channel split"
    ORDER_DELIVERY ||--o{ ORDER_PACK : "pack blocks"
    ORDER_PACK ||--o{ ORDER_PACK_RATIO : "size ratio"
    ORDER_DELIVERY ||--o{ ORDER_LINE_BREAKDOWN : "color x size (derived from packs)"

    SALE_ORDER_STYLE ||--o| BOM : "CMPT only"
    BOM ||--o{ BOM_LINE : "From supplier / From Fortunex"
    BOM_LINE ||--o{ RMPO_LINE : "ordered via"
    RMPO ||--o{ RMPO_LINE : contains
    PARTY ||--o{ RMPO : "material supplier"

    TA_TEMPLATE ||--o{ TA_TEMPLATE_TASK : defines
    SALE_ORDER ||--o{ TA_PLAN : "tracked by"
    TA_PLAN ||--o{ TA_TASK : contains
    SALE_ORDER_STYLE ||--o{ APPROVAL_ITEM : "lab dip / bulk / FIT / PP"
    SALE_ORDER_STYLE ||--o{ DAILY_PRODUCTION : "cut / sew / wash / finish / pack"

    SALE_ORDER {
        uuid id PK
        uuid company_id "selling entity"
        uuid business_team_id
        string doc_no
        uuid customer_id FK
        uuid end_customer_id "e.g. Walmart behind Catalyst"
        string order_type "FOB|CMPT"
        string price_term "FOB|DDP|LDP"
        uuid payment_term_id
        string currency
        int revision_no
        string status
    }
    SALE_ORDER_STYLE {
        uuid id PK
        uuid sale_order_id FK
        uuid style_id FK
        uuid costing_id FK
        string buyer_po_no
        decimal unit_price "sale price"
        string price_basis "PCS|PACK|CARTON"
        decimal total_qty
    }
    ORDER_DELIVERY {
        uuid id PK
        uuid sale_order_style_id FK
        string channel "INITIAL_SET|STORE_REPL|ECOM|BULK"
        date ex_factory_date
        date handover_date
        date in_store_date
        uuid destination_port_id
        string ship_to "DC / warehouse"
    }
    ORDER_LINE_BREAKDOWN {
        uuid id PK
        uuid order_delivery_id FK
        uuid style_color_id
        uuid size_id
        decimal qty
        decimal unit_price
        string upc
    }
    COSTING {
        uuid id PK
        uuid style_id FK
        string costing_stage "DEVELOPMENT|ORDER"
        int round_no
        string order_type "FOB|CMPT"
        decimal sale_price
        decimal factory_price
        decimal internal_expense_total
        decimal margin
        string status
    }
    TA_TASK {
        uuid id PK
        uuid ta_plan_id FK
        string task_code
        date planned_date
        date actual_date
        uuid responsible_user_id
        string status
        uuid delay_reason_id
    }
```

### 4.3 Sourcing (factory side) & Quality

```mermaid
erDiagram
    PARTY ||--|| FACTORY_PROFILE : "factory details"
    FACTORY_PROFILE ||--o{ FACTORY_CERTIFICATION : holds
    FACTORY_PROFILE ||--o{ COMPLIANCE_AUDIT : audited
    COMPLIANCE_AUDIT ||--o{ CORRECTIVE_ACTION : "CAP"
    FACTORY_PROFILE ||--o{ FACTORY_SCORECARD : "rated monthly"

    SALE_ORDER_STYLE ||--o{ FACTORY_ALLOCATION : "allocated (Mgmt approved)"
    PARTY ||--o{ SALES_CONTRACT : "factory"
    SALES_CONTRACT ||--o{ SALES_CONTRACT_REVISION : "Rev n + date"
    SALES_CONTRACT ||--o{ SC_LINE : "20-30 styles"
    ORDER_LINE_BREAKDOWN ||--o{ SC_LINE : "factory qty & price"
    SALES_CONTRACT ||--o| CBD : "cost breakdown & reserves"

    DEFECT_CATEGORY ||--o{ DEFECT_CODE : groups
    SALES_CONTRACT ||--o{ INSPECTION : inspected
    ORDER_DELIVERY ||--o{ INSPECTION : "lot of"
    INSPECTION ||--o{ INSPECTION_DEFECT : records
    DEFECT_CODE ||--o{ INSPECTION_DEFECT : classifies
    SALE_ORDER_STYLE ||--o{ LAB_TEST : "GPT"
    SALE_ORDER ||--o{ QUALITY_CLAIM : "complaint"

    SALES_CONTRACT {
        uuid id PK
        uuid company_id "selling entity"
        string sc_no "FL-WAL-SSL-26110"
        uuid factory_id FK
        uuid customer_id FK
        string order_type "FOB|CMPT"
        string price_basis "FOB|DDP"
        int revision_no
        date revision_date
        decimal total_qty
        decimal total_value "factory value"
        string status
    }
    SC_LINE {
        uuid id PK
        uuid sales_contract_id FK
        uuid order_line_breakdown_id FK
        decimal qty
        decimal factory_unit_price
    }
    CBD {
        uuid id PK
        uuid sales_contract_id FK
        decimal sale_value
        decimal factory_value
        decimal freight_reserve
        decimal duty_reserve
        decimal finance_reserve
        decimal other_reserve
        decimal expected_margin
    }
    INSPECTION {
        uuid id PK
        string doc_no
        string inspection_type "PPM|INLINE|PRE_FINAL|FINAL|RE"
        string inspected_by "FORTUNEX_QA|THIRD_PARTY"
        date inspection_date
        int lot_qty
        int sample_qty
        string result "PASS|FAIL|HOLD"
    }
```

### 4.4 Commercial & Logistics

```mermaid
erDiagram
    SALE_ORDER ||--o{ SHIPMENT_PROJECTION_LINE : "projected (PO + 50 days)"
    SHIPMENT_PROJECTION ||--o{ SHIPMENT_PROJECTION_LINE : contains
    SHIPMENT ||--o{ CONTAINER_COSTING : "vs CBD freight reserve"
    SHIPMENT ||--o{ SHIPMENT_LINE : contains
    ORDER_DELIVERY ||--o{ SHIPMENT_LINE : shipped
    SALES_CONTRACT ||--o{ SHIPMENT_LINE : "from factory SC"
    SHIPMENT ||--o{ SHIPMENT_GATE_EVENT : "gates 01-15"
    SHIPMENT ||--o{ CONTAINER : stuffed
    PARTY ||--o{ SHIPMENT : "forwarder / carrier / CFS"

    SHIPMENT ||--o{ VENDOR_INVOICE : "factory invoice + PL"
    SHIPMENT ||--o{ COMMERCIAL_INVOICE : "buyer CI"
    COMMERCIAL_INVOICE ||--o{ COMMERCIAL_INVOICE_LINE : lines
    SHIPMENT ||--o{ PACKING_LIST : "piece-wise / container-wise"
    VENDOR_INVOICE ||--o{ VENDOR_INVOICE_LINE : lines
    VENDOR_INVOICE ||--o| PACKING_LIST : "factory side"
    COMMERCIAL_INVOICE ||--o| PACKING_LIST : "buyer side"
    PACKING_LIST ||--o{ PACKING_LIST_LINE : "carton ranges"
    PACKING_LIST_LINE ||--o{ PACKING_LIST_LINE_SIZE : "size ratio, UPC"
    ORDER_PACK ||--o{ PACKING_LIST_LINE : "packed as"
    CONTAINER ||--o{ BOOKING_LINE : "per buyer PO"
    INVOICE_PROFILE ||--o{ COMMERCIAL_INVOICE : "printed defaults"
    SHIPMENT ||--o{ SHIPPING_DOCUMENT : "BL draft, COO, IC, GSP"
    COMMERCIAL_INVOICE ||--o{ BANK_SUBMISSION : "bank-to-bank"
    BANK_SUBMISSION ||--o{ COURIER_TRACKING : "tracking nos"
    BUYER_LC ||--o{ BANK_SUBMISSION : "optional (e.g. Arvind)"

    SHIPMENT ||--o| US_IMPORT_FILING : "ISF / AMS"
    SHIPMENT ||--o{ DDP_DELIVERY : "trucker, appointment, POD"
    SHIPMENT ||--o{ LOGISTICS_COST_BILL : "freight / duty / trucking (±3%)"

    SHIPMENT {
        uuid id PK
        uuid company_id
        string doc_no
        string mode "SEA|AIR|SEA_AIR|COURIER"
        string price_term "FOB|DDP|LDP"
        uuid pol_id
        uuid pod_id
        string mbl_no
        string hbl_no
        date etd
        date eta
        smallint current_gate "1-15"
        string status
    }
    CONTAINER_COSTING {
        uuid id PK
        uuid shipment_id FK
        decimal total_cbm
        decimal freight_cost
        decimal delivery_cost
        decimal extra_drop_cost
        decimal cost_per_pc
        decimal avg_reserve_per_pc
        string approval_status
    }
    COMMERCIAL_INVOICE {
        uuid id PK
        uuid company_id
        string invoice_no
        uuid shipment_id FK
        uuid customer_id
        string currency
        decimal invoice_value
        date invoice_date
        date due_date
        string status "DRAFT|SUBMITTED|CHECKED|VERIFIED|RELEASED|CANCELLED"
    }
    BANK_SUBMISSION {
        uuid id PK
        uuid commercial_invoice_id FK
        uuid negotiating_bank_id
        date dispatched_on
        date boe_acknowledged_on
        string bl_status "SURRENDERED|BANK_TO_BANK"
        string status
    }
    LOGISTICS_COST_BILL {
        uuid id PK
        uuid shipment_id FK
        uuid billing_party_id
        string bill_type "FREIGHT|DUTY|DELIVERY|OTHER"
        decimal amount
        decimal approved_amount
        decimal variance_pct
        string status
    }
```

Packing lists, invoices and bookings are detailed in [09 §5](09-shipping-documents.md#5-data-model): a packing-list line is a carton **range**, and factory and buyer documents are separate records with separate price sources.

### 4.5 Finance

```mermaid
erDiagram
    COMPANY ||--o{ GL_ACCOUNT : "chart of accounts"
    GL_ACCOUNT ||--o{ GL_ACCOUNT : "parent"
    COMPANY ||--o{ COST_CENTER : has
    POSTING_RULE }o--|| GL_ACCOUNT : "maps event to"

    JOURNAL_ENTRY ||--o{ JOURNAL_LINE : "balanced lines"
    GL_ACCOUNT ||--o{ JOURNAL_LINE : posted
    COST_CENTER ||--o{ JOURNAL_LINE : analysed
    FISCAL_PERIOD ||--o{ JOURNAL_ENTRY : "in period"

    PARTY ||--o{ AR_INVOICE : "customer"
    PARTY ||--o{ AP_BILL : "vendor"
    AR_INVOICE ||--o| JOURNAL_ENTRY : posts
    AP_BILL ||--o| JOURNAL_ENTRY : posts
    RECEIPT ||--o{ RECEIPT_ALLOCATION : allocates
    AR_INVOICE ||--o{ RECEIPT_ALLOCATION : settled
    PAYMENT ||--o{ PAYMENT_ALLOCATION : allocates
    AP_BILL ||--o{ PAYMENT_ALLOCATION : settled
    BANK_ACCOUNT ||--o{ RECEIPT : into
    BANK_ACCOUNT ||--o{ PAYMENT : from
    BANK_ACCOUNT ||--o{ BANK_STATEMENT_LINE : statement
    BANK_STATEMENT_LINE ||--o| RECONCILIATION_MATCH : matched

    SALES_CONTRACT ||--o{ AR_INVOICE : "sale side"
    SALES_CONTRACT ||--o{ AP_BILL : "factory side (0% tolerance)"
    SALES_CONTRACT ||--|| CONTRACT_PNL : "closed with"
    RECEIPT ||--o{ PAYMENT_RELEASE : "back-to-back trigger"
    PAYMENT_RELEASE ||--o| PAYMENT : releases
    AR_INVOICE ||--o{ REBATE_CHARGEBACK : "contra-revenue"
    COMPANY ||--o{ INTERCOMPANY_LINK : "IC party mapping"
    JOURNAL_ENTRY ||--o| TALLY_SYNC_LOG : "pushed to Tally (if kept)"

    JOURNAL_ENTRY {
        uuid id PK
        uuid company_id
        string doc_no
        date posting_date
        uuid fiscal_period_id
        string source_module
        uuid source_doc_id
        string source_event
        string status "DRAFT|POSTED|REVERSED"
        uuid reversal_of_id
    }
    JOURNAL_LINE {
        uuid id PK
        uuid journal_entry_id FK
        uuid gl_account_id FK
        uuid cost_center_id
        uuid party_id
        string currency
        decimal debit_fc
        decimal credit_fc
        decimal fx_rate
        decimal debit_base
        decimal credit_base
    }
    GL_ACCOUNT {
        uuid id PK
        uuid company_id
        string code
        string name
        string account_type "ASSET|LIABILITY|EQUITY|INCOME|EXPENSE"
        bool is_postable
        string currency_restriction
    }
```

Finance invariants (enforced in domain + DB constraint trigger): every posted journal balances in base currency; posted entries are immutable — corrections are **reversals**; closed periods reject postings.

Finance notes (revised 2026-12-09): AR invoices, AP bills and receipts carry `sales_contract_id` so that **contract P&L** (sales − factory − raw material − testing − duty − freight − finance) comes straight from posted documents. Whether `JOURNAL_ENTRY` is the book of record, or is only built to push vouchers to **Tally Prime** per entity, is a pending strategic decision. The model supports both. Group COA per entity (HK, UAE, US, BD) follows `Fortunex_Group_Entity_COA.xlsx`.

### 4.6 HR

```mermaid
erDiagram
    COMPANY ||--o{ EMPLOYEE : employs
    DEPARTMENT ||--o{ EMPLOYEE : "works in"
    DESIGNATION ||--o{ EMPLOYEE : holds
    EMPLOYEE ||--o{ EMPLOYEE : "reports to"
    EMPLOYEE ||--o| USER : "login"
    EMPLOYEE ||--o{ EMPLOYMENT_HISTORY : "transfers / promotions"
    EMPLOYEE ||--o{ ATTENDANCE_LOG : punches
    EMPLOYEE ||--o{ LEAVE_REQUEST : requests
    LEAVE_TYPE ||--o{ LEAVE_REQUEST : "of type"
    EMPLOYEE ||--o{ LEAVE_BALANCE : has
    SALARY_STRUCTURE ||--o{ SALARY_COMPONENT : contains
    EMPLOYEE ||--o{ EMPLOYEE_SALARY : "effective-dated"
    PAYROLL_RUN ||--o{ PAYSLIP : produces
    EMPLOYEE ||--o{ PAYSLIP : receives
    PAYSLIP ||--o{ PAYSLIP_LINE : lines
    EMPLOYEE ||--o{ EXPENSE_CLAIM : claims

    EMPLOYEE {
        uuid id PK
        uuid company_id
        uuid branch_id
        string employee_no
        string full_name
        date join_date
        string employment_status
        bytea national_id_enc
    }
    EMPLOYEE_SALARY {
        uuid id PK
        uuid employee_id FK
        uuid salary_structure_id
        decimal gross
        date effective_from
        date effective_to
    }
```

### 4.7 Platform: workflow, documents, AI, audit

> The `ai` schema shown here is replaced by the fuller design in [08 §8](08-ai-native-architecture.md#8-data-model): inbound documents, extraction runs and fields, drafts, recommendations, prompts, invocations and evaluation sets, plus the `[AI]` provenance columns on business records.

```mermaid
erDiagram
    WORKFLOW_DEFINITION ||--o{ WORKFLOW_STATE : has
    WORKFLOW_DEFINITION ||--o{ WORKFLOW_TRANSITION : allows
    APPROVAL_MATRIX ||--o{ APPROVAL_MATRIX_STEP : "levels by amount/buyer"
    WORKFLOW_INSTANCE ||--o{ APPROVAL_TASK : generates
    APPROVAL_TASK }o--|| USER : "assigned to"

    DOC_TEMPLATE ||--o{ DOC_TEMPLATE_VERSION : versioned
    DOC_TEMPLATE_VERSION ||--o{ GENERATED_DOCUMENT : renders
    GENERATED_DOCUMENT ||--o{ DOC_DISTRIBUTION : "sent / archived"

    AI_CONVERSATION ||--o{ AI_MESSAGE : contains
    AI_MESSAGE ||--o{ AI_TOOL_CALL : invokes
    KNOWLEDGE_SOURCE ||--o{ KNOWLEDGE_CHUNK : "chunked into"

    OUTBOX_EVENT {
        uuid id PK
        string event_type
        uuid aggregate_id
        jsonb payload
        timestamptz occurred_at
        timestamptz dispatched_at
        int attempts
    }
    AUDIT_LOG {
        uuid id PK
        timestamptz occurred_at
        uuid company_id
        uuid user_id
        string action
        string entity_table
        uuid entity_id
        jsonb changes
        string request_id
        string prev_hash
        string row_hash
    }
    GENERATED_DOCUMENT {
        uuid id PK
        string entity_type
        uuid entity_id
        uuid template_version_id
        string blob_path
        string sha256
        string verify_code
    }
    KNOWLEDGE_CHUNK {
        uuid id PK
        uuid company_id
        string source_type
        uuid source_id
        text content
        vector embedding
        jsonb acl_scope
    }
    WORKFLOW_INSTANCE {
        uuid id PK
        string entity_type
        uuid entity_id
        uuid definition_id
        string current_state
    }
```

## 4.8 Key integrity rules (summary)

1. `SUM(order_line_breakdown.qty)` = `order_style.total_qty` (enforced in domain; checked by nightly integrity job).
2. Shipment quantity per breakdown line ≤ ordered qty × (1 + allowed tolerance).
3. Booking / ex-factory without a **passed final inspection** raises a warning to Commercial and the merchant; it does not block (Fortunex decision 18 Nov 2026). Booking **is** blocked until container costing is approved when the cost is above the average CBD freight reserve.
4. Vendor invoice must match SC/GMPO price exactly (0% tolerance) and shipped qty ≤ SC qty × buyer tolerance; any difference needs approval. Where a buyer LC exists, invoice value ≤ remaining LC balance and ship date ≤ last-ship date. The factory's invoice takes its price only from the SC and the buyer's commercial invoice only from the Sale Order; neither falls back to the other ([09 §4](09-shipping-documents.md#4-two-sets-of-documents-never-mixed)).
5. Journal entries balance; posted entries immutable.
6. Approvals cannot be performed by the document creator where SoD is configured.
7. Revising an approved Sale Order or Sales Contract creates a new revision (Rev n + date, Management approval); the previous snapshot is frozen (JSONB snapshot + diff). Banks reject an SC without Rev no. and date.
8. Factory/supplier payment is released only after the buyer receipt for that contract is recorded (back-to-back), approved by Accounts Manager then Management.
9. Shipment gates move forward only; going back needs Commercial Manager approval with a reason.
