# 9. AI-Native Architecture — AI as a core platform layer

**Version:** 1.0 · 2026-12-10 · **Status:** accepted by the ERP lead (2026-12-10) · **Decision record:** [ADR-0002](../adr/0002-ai-native-platform.md)
**Replaces:** [01 §1.7](01-system-architecture.md) (AI architecture) and module 10 "AI Assistant" in [02](02-module-hierarchy.md). **Extends:** [06 DB design](06-mvp-database-design.md) with the `[AI]` column set and the `ai` schema, and [07 roadmap](07-phase2-roadmap.md) with the AI Platform Core in Sprint 1.

Fortunex ERP is designed so that **documents drive the ERP**. A buyer PO, tech pack, invoice or stuffing report enters the system, AI reads and understands it, business rules check it, and a person reviews a ready-made draft instead of typing. SOP approvals stay with people. Over time, document types that prove accurate may run with less human effort, under rules Management sets.

---

## 1. Principles

| # | Principle | What it means in the code |
|---|---|---|
| P1 | **AI is a platform layer, not a module** | `fortunex.platform.ai` sits beside tenancy, identity, audit and approvals. Business modules call it and register their document types with it. It never imports a business module. |
| P2 | **AI drafts, people decide** | AI output is always a *draft* or a *recommendation*. Committing a transaction goes through the module's own service, the same code a person's entry uses, with the same validation, permissions and audit. |
| P3 | **Approvals stay human** | The approval engine accepts decisions only from users. AI may attach a recommendation to an approval step, with reasons and evidence; it can never approve, reject or return. |
| P4 | **Rules beat models** | Deterministic business rules (totals reconcile, master data exists, dates are possible, SOP gates) run on every AI draft. A rule failure can lower confidence or block acceptance; a model cannot override it. |
| P5 | **Every value is explainable** | Each AI-filled field records its value, confidence, and source location (file, page, cell or bounding box), plus what the reviewer changed. Each run records the prompt version, model and cost. |
| P6 | **Confidence is earned, not self-reported** | Confidence is the lowest of: the independent verification score, the business-rule result and the master-data match ([§6](#6-confidence-model)). |
| P7 | **Autonomy is configured per document type** | Levels L0–L3 per company, document type and action ([§7](#7-autonomy-levels-and-guardrails)). Each step up needs measured accuracy on Fortunex's own documents. |
| P8 | **Learning needs approval** | Corrections are measured automatically. Proposed rules, buyer format mappings and prompt changes go live only after a named owner approves them. |
| P9 | **Same security as people** | AI acts *on behalf of* the user who uploaded the document, or a named service identity for mailbox intake. It sees only what that identity may see. Row-level security applies to AI queries and to vector search. |
| P10 | **Provider-independent** | Models are reached through a gateway port. Gemini is the first provider; swapping or adding one changes an adapter, not the modules. |

---

## 2. The existing AI engine: the ERP Automation Hub, and what it gives us

The engine is `D:\ERP Agent`, the **Fortunex ERP Automation Hub** (private repository `ABD1743/fortunex-erp-hub`). It was analysed from its code, its master rules file (`CLAUDE.md`) and its working rules (`knowledge/rules/`). The analysis covers:

- **Program:** Python, about 25,000 lines including 339 tests and 43 real sample documents with expected outputs (`tests/expected.json`). It is last documented on 1 Dec 2026.
- **Purpose:** it reads buyer and supplier documents and **enters them into BlueKaktus Mozart through a browser bot** (Playwright), currently against the Mozart *test* server.
- **How people use it:** a local dashboard. Its order is read → plan → dry run → a person approves → live entry.
- **Libraries:** pdfplumber, openpyxl and xlrd for reading files; Gemini (default) or Claude as an AI reader fallback; a SQLite knowledge store.

### 2.1 What it does today (verified in the code)

| Capability | How | Hub files |
|---|---|---|
| **Document recognition** | Recognises a file by its content, not its name: buyer PO, order Excel, cost sheet, packing instruction, tech pack, shipment advice, factory/vendor invoice, or "nothing to enter" (lab reports, BLs, LCs, BOM and barcode lists, trackers) | `workflows.detect` |
| **Fixed-layout buyer readers, no AI** | Wal-Mart USA and Canada (.rtf), Aeropostale/SPARC (Infor Nexus wholesale, e-SPS international), Lucky Brand, Arvind, Cencosud PI, Wrogn, U.S. Polo, Turtle, Falabella PI, Catalyst PO, and the old-ERP Sales Order template. **Every reader checks the document's own totals** and marks a row ERROR when they differ | `walmart_po.py`, `aero_po.py`, `sparc_po.py`, … `po_reader.py`, `order_excel_reader.py` |
| **Cost sheets** | CBD, old-ERP costing PDF and LDP sheets with fabric/trim sections. Lines are reconciled to the sheet's totals. When there are several versions, a person must choose one; CM/WASH and shared-cost sheets are left to a person | `costing_reader.py` |
| **Tech packs** | Six buyer layouts (Walmart/Catalyst graphic packs, Walmart PLM, Centric/Aeropostale, Nautica grids, multi-style packs, Ocean Pacific). Reads style, customer, brand, season, fabric, wash, fit, colourways, BOM, trims and measurements, then creates the style and the sample | `techpack.py`, `config/techpack.json` |
| **Packing, shipment, vendor invoice, BOM preparation** | Packing instruction → style packing; shipment advice → shipment draft; factory invoice → vendor invoice draft; BOM lines prepared for the material owner (Asad), not entered | `packing_reader.py`, `shipment_reader.py`, `vendor_invoice_reader.py`, `bom_prep.py` |
| **AI reader fallback** | Used only when no fixed reader recognises a file. Uses structured JSON output in the hub's own shapes, a cache keyed by content hash + provider + prompt + schema, and a usage log. AI-read rows are always marked for review | `ai_reader.py` |
| **Master-data matching and learned corrections** | Customer, brand and season maps. Corrections are remembered *per buyer* (buyer style → ERP style, PO customer → ERP customer, colour/size/term). Prices are never guessed, copied or remembered | `mappings.py`, `config/*.json` |
| **Duplicate prevention** | Three layers: file hash, document business key (PO no. + styles, invoice no. + factory, container), and an action idempotency key | `dedupe.py` |
| **Human control** | A plan per row with a row hash. An approval is valid only for an unchanged row, after a dry run, and expires after 24 h. Rows are tiered read-only / draft / record. There is a written **people-only actions** list. Three independent write locks guard every dry run, and the management copy is review-only | `plans.py`, `erp/safety.py`, `knowledge/rules/01-people-only-actions.md` |
| **Operations** | Run ledger, checkpoints and resume, error classes with known fixes, failure capsules, and a crawler that maps BlueKaktus screens | `engine.py`, `knowledge/ledger.py`, `knowledge/erp_kb.py`, `tools/discover_erp.py` |

**What it does not have** and the ERP must add: OCR for scanned PDFs (it reports them as unreadable), mailbox intake (no Graph or IMAP code), multi-user server operation (a local dashboard without its own login), PostgreSQL and company-level tenancy, and field-level confidence with source locators (rows carry READY / CHECK / ERROR with a message instead).

### 2.2 How it becomes part of Fortunex ERP

| Hub part | Decision |
|---|---|
| Recognition, fixed-layout readers, cost sheet, tech pack, packing, shipment and invoice readers, with their tests and sample corpus | **Extract into one shared, framework-free Python package, `fortunex-docintel`.** The readers already depend only on the standard library, openpyxl and pdfplumber. The package outputs a neutral document model (`BuyerOrder`, `CostSheet`, `PackingInstruction`, `TechPack`, `ShipmentAdvice`, `VendorInvoice`) with status, messages and source locations. **The Hub (for Mozart) and Fortunex ERP both use the same package**, so a buyer layout fixed once is fixed in both systems during the Mozart overlap |
| AI reader | Moves into the package behind a provider interface. In the ERP it is called through the model gateway (budgets, `ai.invocation`), and the content-hash cache becomes a table |
| READY / CHECK / ERROR and their messages | Become rule results on the draft. ERROR blocks acceptance; CHECK is amber with the hub's message; READY with reconciled totals is green for fixed-layout reads. AI reads are never green until the verifier agrees ([§6](#6-confidence-model)) |
| Learned corrections and buyer maps | Become `ai.buyer_format` and mapping rows per buyer, migrated from the hub's `knowledge.db` with their rules intact (buyer-scoped, never prices) |
| Business keys for duplicates | Become unique constraints and duplicate rules in the ERP modules (for example buyer PO no. per party) |
| Plan → dry run → approve → live, risk tiers | Not needed as such: the ERP creates drafts through its own services in one transaction, and nothing is committed until a person accepts it. The **people-only actions list is adopted as the "never L3" list** ([§7](#7-autonomy-levels-and-guardrails)) |
| Playwright bot, recipes, write guards, crawler and the BlueKaktus screen knowledge | **Not used by Fortunex ERP**, which has APIs. They stay in the Hub to serve Mozart and retire with Mozart (ADR-0001). The crawler's Mozart field maps help the data migration |
| `knowledge/rules/*.md` (costing approval flow, BOM for Asad, commercial chain, order life cycle, CRP findings) | Inputs to each module's AI automation analysis ([§9](#9-definition-of-ready-for-every-business-module)) |
| `tests/samples` and `expected.json` | Seed of the ERP evaluation set (`ai.eval_case`) |

### 2.3 The IT Service Desk (`D:\Fortunex-AI`)

This folder was analysed first by mistake. It is the **Fortunex AI Service Desk**, IT support in Microsoft Teams, and stays a separate product. Three parts fill gaps in the Hub and are ported:

- its **scanned-page OCR and file-safety limits**, which go into `fortunex-docintel`;
- its **quota-aware Gemini client**, which goes into the model gateway;
- its **independent verification pattern** (a second call scores how well the sources support the answer; confidence is the lower score), which becomes the field verifier.

Its Teams adapter is a candidate for the Notification Framework.

---|---|---|---|
| `knowledge/extract.py` | Reads PDF, DOCX, XLSX, CSV, TXT, RTF, ZIP and images into located sections ("page 3", "sheet X, rows 2–21"). Falls back to OCR for scanned pages. Defends against zip bombs, huge images, password-protected files and row floods | High | **Port** into `platform.ai.documents.reader`. Becomes the first stage of Document Intelligence. Keep its limits and locators; extend locators to cell and bounding box for evidence |
| `ai/gemini.py` | Gemini client: JSON-schema output, per-minute limiter, a separate allowance for background work, short-term versus daily quota handling, pause after repeated failures, and logs that never contain document text or keys | High | **Port** into `platform.ai.gateway.providers.gemini`. Its limits become per-company budgets; calls are recorded in `ai.invocation` |
| `ai/assistant.py` | One call triages and drafts, then a *separate* call scores coverage and support. Confidence is the lower score. Answers below threshold are refused; only cited sources may be used | High (pattern) | **Reuse the pattern**: an extractor plus an independent verifier, with confidence as the minimum ([§6](#6-confidence-model)). The IT-specific prompts are not reused |
| Data rule in prompts, `core/redact.py` | Treats document content as data and never follows instructions inside it; hides passwords | Good | **Port** as gateway guardrails, applied to every prompt |
| `learning/service.py` | Drafts a lesson from a fixed ticket; an admin edits and approves it before search may use it; reopening withdraws it | Good (pattern) | **Reuse the pattern** for rule proposals, buyer format mappings and prompt versions ([§4.7](#47-learning-and-prompt-management)) |
| `knowledge/store.py` (FAISS) | In-memory vector index rebuilt from the database at start; de-duplicated chunks | Fit for one tenant | **Replace** with pgvector in PostgreSQL (`ai.knowledge_chunk`), so search obeys company RLS and data scopes |
| `db/models.py` `Notification` | Saved alerts with retries | Fit | **Superseded** by the ERP Notification Framework (Sprint 1, module 2), which follows the same outbox idea |
| `channels/teams.py`, `cards.py` | Teams bot, adaptive cards, token and tenant checks | Good | **Port later** as a Teams channel of the Notification Framework and the ERP assistant (approve from Teams, ask the ERP) |
| `tickets/*`, `reports/*` | IT tickets, SLA and reports | Domain-specific | **Not used** by the ERP. The Service Desk stays a separate product |

**Why port and not import:** the engine is FastAPI and SQLAlchemy with its own users table, its own audit and integer keys. Fortunex ERP is Django with UUIDv7 keys, RLS, the hash-chained audit log and the request context. Importing the engine would bring a second ORM, a second identity model and a second audit trail into a 20-year system. Porting the listed components, with their tests, costs about two weeks and leaves one consistent platform.

---

## 3. Revised layered architecture

```
 ┌───────────────────────────────────────────────────────────────────────────────────────────┐
 │ CHANNELS      Web portal (React) · Mobile (React Native) · Teams · shared mailboxes (Graph) │
 │               · buyer/factory portals · API clients                                          │
 └──────────────┬────────────────────────────────────────────────────────────────────────────┘
                │ uploads, e-mails, questions, user actions — all through /api/v1
 ┌──────────────▼────────────────────────────────────────────────────────────────────────────┐
 │ AI DECISION LAYER  (fortunex.platform.ai)                                                     │
 │  Intake → Classify → Extract → Verify │ Agents & tools │ Recommendations │ Assistant (ask)  │
 │  Prompt registry · Model gateway (Gemini) · Guardrails · Budgets · ai.invocation log        │
 └──────────────┬────────────────────────────────────────────────────────────────────────────┘
                │ proposes drafts / recommendations — never commits
 ┌──────────────▼────────────────────────────────────────────────────────────────────────────┐
 │ BUSINESS RULES ENGINE  (fortunex.platform.rules + each module's domain rules)                │
 │  Validation rules per document type · master-data matching · SOP gates (R01–R41)            │
 │  Same rules for AI drafts and for human entry                                               │
 └──────────────┬────────────────────────────────────────────────────────────────────────────┘
 ┌──────────────▼────────────────────────────────────────────────────────────────────────────┐
 │ HUMAN REVIEW & WORKFLOW                                                                       │
 │  Draft review (record form in review mode) → module service creates the record             │
 │  → SOP approval engine (people only; AI recommendation visible) → status APPROVED / posted   │
 └──────────────┬────────────────────────────────────────────────────────────────────────────┘
 ┌──────────────▼────────────────────────────────────────────────────────────────────────────┐
 │ BUSINESS MODULES  mer · src · com · qa · fin · hr — domain, services, APIs                   │
 └──────────────┬────────────────────────────────────────────────────────────────────────────┘
 ┌──────────────▼──────────────────────────────┐  ┌──────────────────────────────────────────┐
 │ DATABASE  PostgreSQL 17 · RLS · audit chain  │  │ DOCUMENT MANAGEMENT  Blob storage ·        │
 │ · pgvector · [AI] provenance on records      │◄─┤ attachments · generated documents ·      │
 │ · ai schema (runs, fields, drafts, prompts)  │  │ SharePoint archive (Graph)                │
 └─────────────────────────────────────────────┘  └──────────────────────────────────────────┘
```

The order matters. AI sits *above* rules and workflow, so nothing it produces reaches the database without passing the same rules and approvals as a person's entry. Document Management is drawn beside the database because every AI draft links back to the stored source file, and every generated document links to its record.

### 3.1 The document-to-transaction flow (all document types)

```
 ① Intake          upload (web / mobile / Teams) · shared mailbox via Graph · portal · API
                   → attachment stored (SHA-256, malware scan) → ai.inbound_document RECEIVED
 ② Classify        doc type + buyer + format (e.g. BUYER_PO / Walmart / Infor Nexus), with confidence
                   → links to an existing record if one matches (PO no., SC no., style)
 ③ Read            reader turns the file into located sections (page, sheet/cell, OCR box)
 ④ Extract         doc-type extractor (prompt version + JSON schema) → structured payload
 ⑤ Verify          independent verifier scores support per field · rules engine validates ·
                   master-data matcher resolves party, style, colour, size, port, HS code
 ⑥ Draft           ai.draft READY_FOR_REVIEW with field confidence and evidence
                   (L3 + all gates green → module service called directly, flagged for audit)
 ⑦ Review          user opens the record form in review mode: low-confidence fields highlighted,
                   source shown beside each field; edits are captured as corrections
 ⑧ Accept          module service creates or updates the record (status DRAFT/PENDING),
                   [AI] provenance set: ai_generated, ai_confidence, ai_reviewed_by/at, run id
 ⑨ Approve         SOP approval engine where the SOP requires it (people only)
 ⑩ Commit          APPROVED / posted · downstream events (numbering, notifications, next step)
```

Mapping to the requested human workflow: **AI Draft** = ⑥, **Human Review** = ⑦–⑧, **Approval** = ⑨, **ERP Commit** = ⑩. Rejected or abandoned drafts never touch business tables. They stay in `ai.draft`, where they still count toward accuracy measurement.

---

## 4. Components of the AI platform

### 4.1 Document intake

* **Sources:** web and mobile upload on any record or in the *Document Inbox*; Teams attachment; **shared mailboxes read through Microsoft Graph** (for example `po@`, `commercial@`; one subscription per mailbox with delta sync); buyer and factory portals; API.
* Every file becomes a version of a `core.document` (Attachment & Document Intake, *implemented*: blob, SHA-256, size, content sniffing, malware scan, reading with OCR, rule-based classification; [guide](../modules/document-intake.md)). A file already received with the same hash is linked, not processed again.
* E-mail body and metadata (sender, subject, received time) are kept as context, never as instructions. A sender is mapped to a party by domain.
* Intake works without AI. If the model is unavailable, documents wait in `RECEIVED` and are retried; nothing is lost and nobody is blocked from keying manually.

### 4.2 Document Intelligence: read, classify, extract, verify

* **Readers** come from `fortunex-docintel` ([§2.2](#22-how-it-becomes-part-of-fortunex-erp)). **Fixed-layout buyer readers run first** and check the document's own totals. The AI reader is used only when no fixed reader recognises the file. Scanned pages go to OCR through the gateway. Excel stays tabular, with header-repeated rows, so a row is meaningful alone.
* **Classifier**: one call returns document type, buyer or format, language, and candidate references (PO no., SC no., style no., invoice no.) with confidence. Known buyer layouts are recognised first by the Hub's content rules (`detect`) before the model is asked; the model only classifies what they do not recognise.
* **Extractors** are registered per document type by the owning module: `register_extractor("BUYER_PO", schema=BuyerPOPayload, prompt="mer.buyer_po", mapper=…)`. The schema is a Pydantic model, so the model must return it exactly. The mapper turns the payload into the module's command, for example `CreateSaleOrder`.
* **Verifier**: a separate call, with a different prompt, scores how well the source supports each extracted field (the Service Desk "support" score, per field). Fields without evidence score 0. Fixed-layout reads whose totals reconcile need no verifier call.
* **Master-data matcher**: deterministic plus fuzzy (`pg_trgm`) matching of names to masters (party, style, colour, size, port, currency, HS code). Unmatched values are never auto-created; they become review items ("new colour 'Navy Blazer' — create or map?").

### 4.3 Agent framework

An *agent* is a named, versioned task with a goal, allowed tools, a prompt version and an output schema. Examples: `buyer_po_to_sale_order`, `tech_pack_to_style`, `stuffing_report_to_shipment`, `approval_advisor`, `erp_assistant`.

* **Tools** are registered by modules with a permission code and a kind: `read` (query ERP data through selectors, under RLS), `draft` (create an `ai.draft` or `ai.recommendation`) or `notify` (queue a message through the Notification Framework). **There is no `commit` tool kind.** Committing happens only through draft acceptance (human, or L3 auto-accept, which is itself guarded by policy).
* Each run is bounded: maximum steps, maximum tokens and a time limit. It is recorded step by step in `ai.agent_run` / `ai.agent_step`, with tool inputs and outputs, so any outcome can be replayed and explained.
* Agents run in the background worker (Celery, arriving with the Notification Framework) and are idempotent per inbound document.

### 4.4 Business Rules Engine (`fortunex.platform.rules`)

* A rule is code registered for a document type: `@rule("SALE_ORDER", code="SO-QTY-SUM", severity="error")`. Example: the breakdown quantity equals the style quantity. Rules return pass, warning or error, with a message and the fields concerned.
* Configurable thresholds (tolerance %, allowed date windows) live in `rules.rule_setting` per company, so Management can tune them without a release.
* The **same rules run for human entry**, inside the module service. AI drafts additionally run them before review, so the reviewer sees problems up front.
* SOP timing rules (R01–R41) remain in the approval engine and the module services. The rules engine is for data validity.

### 4.5 Recommendations on workflow steps

* Any workflow step can request an AI recommendation, for example on an approval step: "Costing CM is 12% below this buyer's last 5 approved costings — review the CM line". The recommendation is stored in `ai.recommendation` with a suggested action, reasons, evidence links and confidence.
* It is shown on the approval record and in the inbox. **The approver decides.** Whether the approver followed the recommendation is recorded, which measures its usefulness over time.
* Recommendations are generated when a step activates, triggered by the approval engine's `ApprovalStepActivated` event, which already exists.

### 4.6 Assistant (ask the ERP)

* Chat in the web side panel and in Teams. It answers from ERP data through `read` tools and from approved knowledge (SOPs, buyer manuals) through pgvector retrieval, citing records and documents.
* It reuses the Service Desk grounding rule: answer only from cited sources, refuse below the confidence threshold.

### 4.7 Learning and prompt management

* **Prompt registry** (`ai.prompt`, `ai.prompt_version`): prompts are data, versioned, with an owner, status (`DRAFT → TESTING → APPROVED → RETIRED`) and the evaluation score that justified approval. Code refers to a prompt by key; the active approved version is resolved at run time and recorded on every invocation.
* **Evaluation sets** (`ai.eval_case`): real Fortunex documents with reviewed correct outputs (taken from accepted drafts, after the reviewer confirms them). A new prompt or model version must reach the current accuracy on the set before approval.
* **Buyer mappings** start from the Hub's remembered corrections (buyer style → ERP style, PO customer → ERP customer, colours, sizes, terms), migrated per buyer. As in the Hub, they are never used across buyers and never hold prices.
* **Corrections** are captured per field (`ai.extraction_field.corrected_value`). Recurring corrections generate **proposals** (`ai.learning_proposal`), for example "Buyer X writes colour codes as 'NVY-01'; map to Navy", or a new validation rule. An owner approves or rejects each proposal. Approved mappings feed the matcher and extractor hints. Nothing changes behaviour silently.

### 4.8 Model gateway, guardrails and AI audit

* One entry point, `ai.gateway.generate(task, schema, inputs, *, prompt_key, context)`. It picks the provider and model for the task, for example Gemini Pro for reasoning and Gemini Flash for extraction and OCR. It applies guardrails (the data rule, secret redaction, output schema validation), enforces per-company budgets and the call limiter ported from the Service Desk, and writes `ai.invocation`.
* `ai.invocation` (partitioned by month) stores: company, user or service identity, agent run, prompt version, provider and model, token counts, cost, latency, outcome, and a SHA-256 of the input and output. Document text is not duplicated into the log; it stays in the attachment and extraction tables, so it is covered by RLS and retention.
* Material AI events (draft created, accepted, auto-posted, recommendation shown and followed or not, prompt approved, policy changed) are also written to the hash-chained `audit.audit_log`.

### 4.9 Explainability

For any AI-originated record, the UI and API can answer: *which document, which run, which prompt version and model, what each field's value and source were, what the verifier and rules said, who reviewed it, and what they changed.* This comes from the `[AI]` columns, `ai.extraction_field` and `ai.invocation`, without re-running the model.

---

## 5. Draft lifecycle

```
             ┌───────────┐  classify+extract  ┌──────────────┐  verify+rules  ┌──────────────────┐
 intake ───► │ RECEIVED  │ ─────────────────► │  EXTRACTING  │ ─────────────► │ READY_FOR_REVIEW │
             └─────┬─────┘                    └──────┬───────┘                └───┬──────┬───────┘
                   │ unsupported / duplicate         │ failed (retries exhausted)   │      │ reviewer
                   ▼                                 ▼                              │      ▼ rejects
             ┌───────────┐                    ┌──────────────┐        reviewer      │  ┌──────────┐
             │  IGNORED  │                    │    FAILED    │        accepts       │  │ REJECTED │
             └───────────┘                    └──────────────┘                      ▼  └──────────┘
                                         L3 policy + all gates green ──────►  ┌──────────┐
                                                                              │ ACCEPTED │──► module record
                                                                              └──────────┘    (DRAFT/PENDING →
                                                                                               SOP approval)
```

`SUPERSEDED` is set when a newer version of the same source document arrives (for example a revised buyer PO) before review. Accepted drafts are immutable. A later change to the record is an ordinary user edit, audited as usual.

---

## 6. Confidence model

| Signal | Source | Range |
|---|---|---|
| Extraction support | Independent verifier, per field | 0–100 |
| Rule result | Rules engine: error → field capped at 0, warning → capped at 59 | cap |
| Master-data match | Exact → 100, fuzzy → similarity × 100, none → 0 | 0–100 |
| Classification | Classifier confidence for the document type and buyer format | 0–100 |

* **Field confidence** = min(support, match where applicable, rule cap).
* **Draft confidence** = min(classification, the lowest *required*-field confidence). One weak required field makes the whole draft weak, as in the Service Desk, where confidence is the lower of two scores.
* Thresholds per document type and company in `ai.automation_policy`. Defaults: ≥ 90 green, 60–89 amber (the reviewer must look at amber fields), < 60 red (field left empty for manual entry, with the AI suggestion shown).
* **Confidence is not accuracy.** The real accuracy of each document type is measured from reviewer corrections and shown on the AI quality dashboard. It, not the model's score, decides whether a document type may move up an autonomy level.

---

## 7. Autonomy levels and guardrails

| Level | Name | Behaviour |
|---|---|---|
| L0 | Off | No AI for this document type or action. Manual entry only |
| L1 | Suggest | AI fills suggestions beside empty fields; the user types or accepts per field |
| L2 | Draft | **Default.** AI prepares the whole draft; a user reviews and accepts it |
| L3 | Auto-post | When every required field is green and every rule passes, the draft is accepted by the service identity, flagged `ai_reviewed_by = NULL`, and sampled for after-the-fact review |

**Never L3, whatever the configuration** (enforced in code, not only in policy):

* anything that the SOP routes to approval: the record may be created automatically, but the approval stays human;
* financial postings, payments, credit or debit notes, and bank documents;
* anything sent outside the company (buyer, supplier, bank, forwarder);
* master data creation (parties, styles) and price or currency changes;
* deletions and cancellations;
* every action on the Hub's people-only list (`knowledge/rules/01-people-only-actions.md`): submitting or filling another person's costing stage, approving a style, accepting a vendor invoice, finalising a packing list, booking or departing a shipment, editing a record somebody else made, and the order life cycle's "people decide" steps.

**Promotion rule:** a document type may move from L2 to L3 for a company only after ≥ 200 reviewed drafts over at least 30 days with field accuracy ≥ 99% on required fields, approved by the module owner and recorded in `ai.automation_policy` with the evidence. It falls back to L2 automatically if sampled accuracy drops below the threshold.

**Kill switch:** an `ai.manage_automation` user can set any document type, or all of them, to L0 per company immediately. Pending work falls back to manual entry.

---

## 8. Data model

### 8.1 `[AI]` provenance column set

Added to the standard column sets in [06 §7.2](06-mvp-database-design.md).

Applied to every **document and master table that AI may create or fill**: Sale Order, order costing, style, BOM, RMPO, Sales Contract, commercial invoice, packing list, shipment, vendor invoice, party (draft), and so on. Implemented once as `AIProvenanceMixin` in the shared kernel.

| Column | Type | Rule |
|---|---|---|
| `ai_generated` | `bool NOT NULL DEFAULT false` | true when the record was created from an AI draft |
| `ai_confidence` | `numeric(5,2) NULL` | draft confidence at acceptance, 0–100; NULL when not AI-generated |
| `ai_reviewed_by` | `uuid NULL FK adm.user` | who accepted the draft; NULL for L3 auto-post or non-AI records |
| `ai_reviewed_at` | `timestamptz NULL` | when |
| `ai_draft_id` | `uuid NULL` | the `ai.draft` it came from (documented cross-schema reference, [06 §7.12](06-mvp-database-design.md)) |

CHECK constraints: when `ai_generated` is false, all the other columns are NULL. `ai_reviewed_by` and `ai_reviewed_at` are both NULL or both set. `ai_confidence` is between 0 and 100. Partial index `WHERE ai_generated` for quality reporting.

Line tables (order lines, breakdowns, BOM lines) inherit provenance from their header. Their field-level evidence is in `ai.extraction_field`, which avoids four extra columns on millions of rows.

**Not on** approval, audit, identity or tenancy tables: those are never AI-generated.

### 8.2 Schema `ai`

| Table | Scope | Purpose (key columns) |
|---|---|---|
| `ai.document_type` | [G] | Registered document types: code (`BUYER_PO`, `TECH_PACK`, `COMMERCIAL_INVOICE`, `PACKING_LIST`, `STUFFING_REPORT`, `BL`, `VENDOR_INVOICE`, …), owning module, target subject type, extractor key |
| `ai.buyer_format` | [G] | Known layouts per buyer and document type (fingerprint rules, mapping hints); approved learning lands here |
| `ai.automation_policy` | [C] | Per company × document type × action: autonomy level, green/amber thresholds, reviewer role, promotion evidence, `row_version` |
| `ai.prompt`, `ai.prompt_version` | [G] | Prompt key, owner; versioned text, output-schema hash, status, evaluation score, approved by and at |
| ~~`ai.inbound_document`~~ | [C] | *Superseded by `core.document_version` + `core.intake_batch` ([06 §7.18](06-mvp-database-design.md)).* Intake: source (`UPLOAD`, `MAILBOX`, `TEAMS`, `PORTAL`, `API`), attachment id, SHA-256, sender, received at, classified type and buyer format, classification confidence, status, linked subject |
| `ai.extraction_run` | [C] | One extract-and-verify pass: inbound document, document type, prompt versions, model, status, started and finished at, error code |
| `ai.extraction_field` | [C] | Per field: path (`lines[3].sizes.M.qty`), extracted value (jsonb), support score, match score, rule cap, confidence, locator (page, sheet, cell, bbox), corrected value, corrected by |
| `ai.draft` | [C] | Proposed command for the target module: subject type, payload (jsonb, validated by the module's schema), confidence, status ([§5](#5-draft-lifecycle)), rule results, reviewer, accepted subject id, `row_version` |
| `ai.recommendation` | [C] | Workflow-step advice: subject (for example an approval step), suggested action, reasons, evidence, confidence, shown at, outcome (followed / not followed) |
| `ai.agent_run`, `ai.agent_step` | [C] | Agent executions and each tool call (tool, input and output hashes, duration, outcome) |
| `ai.invocation` | [C], partitioned monthly | Every model call: prompt version, provider, model, tokens, cost, latency, outcome, input and output hashes, user or service identity |
| `ai.knowledge_source`, `ai.knowledge_chunk` | [C]/[G] | Approved knowledge for retrieval: chunk text, `vector(768)` embedding with model key (as in the Service Desk), access scope; RLS-filtered |
| `ai.learning_proposal` | [G] | Proposed rule, mapping or prompt change: evidence (correction counts, examples), status, decided by and at |
| `ai.eval_case`, `ai.eval_run` | [G] | Labelled documents with expected outputs; results per prompt and model version |

All tables use the standard `[B]` set (UUIDv7, `row_version`, audit) and company- or group-RLS like the rest of the platform. `ai.extraction_field`, `ai.agent_step` and `ai.invocation` are append-only, except the correction columns on `extraction_field`.

### 8.3 Retention

Inbound files follow the retention of the record they created, which for commercial documents is at least 8 years. Rejected and ignored documents are kept 180 days and then purged, keeping hashes and statistics. `ai.invocation` is kept 2 years online, then archived.

---

## 9. Definition of ready for every business module

No business module design is accepted until it contains an **AI automation analysis** answering these four questions:

1. **Triggers:** which documents start automation (type, typical sources, buyer formats)?
2. **Fields:** which fields can AI fill, with what expected reliability, and which master data must match?
3. **Rules:** which deterministic rules validate the draft?
4. **Human control:** which approvals and actions remain human (the SOP approval matrix and the "never L3" list)?

It must also cover the **API** (draft endpoints, [§10](#10-api-and-ui-conventions)), the **UI** (review mode on the record form) and the **[AI] columns** on its tables.

### 9.1 Order Life Cycle: AI automation analysis

| Lifecycle step | Trigger documents | Fields AI fills | Rules that check the draft | Stays human |
|---|---|---|---|---|
| F01–F02 Inquiry, style (DES-01, PD-01/02) | Tech pack (PDF, Excel, .ai export), buyer inquiry e-mail | Style no., description, buyer, season, fabric and composition, colours, sizes, measurement chart (POMs), construction notes | Buyer and season exist; size range valid for buyer; POM units consistent | Style creation acceptance; new colour or size masters |
| F02 BOM draft (AUD-01) | Tech pack BOM page, trim card, buyer approval sheet | BOM lines: item, placement, consumption, UoM, colour by garment colour, supplier nomination | Items exist in item master or flagged; consumption within category tolerance | BOM audit (AUD-01) and BH/MM approval |
| F03 Buyer PO → Sale Order (MER-02/03) | Buyer PO PDF or Excel (Walmart pack details, Infor Nexus, e-SPS, MBP, 29-column SO template), PO e-mail | Party, PO no., order type (FOB/CMPT), style lines, colour × size × pack breakdown, prices, currency, ship mode, ports, ex-factory and delivery dates, channel | Breakdown sum = line qty; price × qty = PO total; dates feasible against lead time; no duplicate PO no. per buyer | Sale Order approval (MER-03) |
| F04 Order costing (MER-05) | Buyer cost sheet (LAS, CLS, vendor cost form), supplier quotations | Cost lines (fabric, trims, CM, washing, testing, freight), FOB, margin | Totals reconcile; CM and margin within policy band; currency rates from master | BH/MM and Management approval (MGT-02); AI recommendation on the approval |
| F05 RMPO (MER-08) | Supplier PI, quotation, approved BOM | Supplier, items, qty, price, delivery date | Qty ≤ BOM requirement + tolerance; price vs last purchase | RMPO approval |
| F06 Factory allocation, SC / GMPO (PRM-02, MGT-03) | Factory quotation, capacity sheet | Factory price per style, delivery, terms | Factory price vs order costing; CBD reserve gap | Allocation and SC/GMPO approval |
| F10–F14 Commercial documents (COM-02…08) | Factory commercial invoice and packing list, booking confirmation, forwarder stuffing report, BL draft, ISF data | CI and PL lines, cartons, weights, CBM, container, seal, vessel, voyage, ETD/ETA, BL no. | CI qty ≤ SC qty; PL totals = CI totals; carton maths; container capacity; ISF 24-hour rule (R-rules). Packing list and invoice checks SD-01 to SD-14: [09 §6](09-shipping-documents.md#6-rules-engine-checks) | Accepting the factory invoice; finalising the packing list; release to buyer or bank; container costing approval (MGT-04) |
| F15–F17 Shipment and gates | Shipping documents set, inspection certificate, POD | Shipment record, gate evidence attachments, dates | All 15 gates evidenced; dates consistent with vessel schedule | Gate sign-offs required by the SOP |
| F18–F21 Finance (ACC-04) | Vendor and forwarder invoices (see the invoices in the MOZART AI folder), bank advices | Vendor, invoice no., date, lines, amounts, currency, linked shipment or SC | Three-way match (PO/SC, receipt or shipment, invoice); duplicate invoice check; tax rules | Payment approval; all postings (**never L3**) |
| Party onboarding | Supplier registration form, trade licence, bank letter | Party name, addresses, contacts, licence numbers | Duplicate party check (name similarity, licence no.) | Party approval (bank details are never auto-filled into payments) |

---

## 10. API and UI conventions

**API** (every module that registers a document type):

| Endpoint | Purpose |
|---|---|
| `POST /api/v1/ai/documents` | Upload one or more files (optional hint: document type, related record); returns inbound documents |
| `GET /api/v1/ai/documents?status=` | Document Inbox: what arrived, its classification and draft status |
| `GET /api/v1/ai/drafts/{id}` | Draft with payload, field confidence, evidence locators and rule results |
| `PATCH /api/v1/ai/drafts/{id}` | Reviewer corrections (captured per field); `row_version` required |
| `POST /api/v1/ai/drafts/{id}/accept` · `/reject` | Accept calls the module's service and returns the created record; reject needs a reason |
| `GET /api/v1/{module}/{resource}/{id}/ai` | Provenance and explanation of a record |
| `POST /api/v1/{module}/{resource}/drafts/from-document` | Module-specific shortcut ("create Sale Order from this PO file") |
| `GET /api/v1/ai/recommendations?subject=` | Recommendations for a record or approval step |

Errors use the existing RFC 9457 problem codes, adding `ai_unavailable`, `ai_budget_exhausted`, `draft_not_reviewable` and `rule_blocked`.

**UI:**

* **Document Inbox** (Workspace): drag and drop or forward to a mailbox. It shows each document's type, buyer, confidence and status, and opens the draft.
* **Review mode** for every record form: the same form as manual entry, pre-filled. Each field shows a confidence chip (green, amber or red). Selecting a field highlights its source in a document viewer beside the form (page, cell or box). Rule results appear at the top. Accept, Reject and Save corrections sit in the command bar.
* **AI badge** on records created by AI, opening the explanation panel ([§4.9](#49-explainability)).
* **Recommendation card** on approval records (Approve / Reject stay with the user).
* **AI quality dashboard** (Administration): accuracy by document type and buyer, corrections, cost, autonomy level and the evidence behind it, and pending learning proposals.

---

## 11. Decisions needed

| # | Decision | Owner | Needed by |
|---|---|---|---|
| A1 | ~~Accept ADR-0002 (AI as a platform layer, human approvals, L0–L3)~~ — **accepted 2026-12-10** | ERP lead | Done |
| A2 | Gemini **paid tier** (API or Vertex AI in an Asian region) with no-training data terms; free-tier keys are not acceptable for buyer documents | Management, IT | Before the first real document |
| A3 | Monthly AI budget per company, and who receives the budget alert | Finance, ERP lead | AI Platform Core |
| A4 | Which shared mailboxes feed intake (for example `po@`, `commercial@`, `accounts@`) and Graph application consent for `Mail.Read` on those mailboxes only (application access policy) | IT, Entra admin | AI Platform Core |
| A5 | Evaluation set: start from the Hub's 43 samples and expected outputs, then add 30–50 real documents per document type (buyer POs from the MOZART AI *Buyer Input Formats* folder) with outputs confirmed by merchandisers | Merchandising lead | Before the PO-to-Sale-Order draft |
| A6 | Whether the IT Service Desk joins the ERP platform later (shared Teams bot, ERP identity) or stays separate | IT lead | After Phase 2 |
| A7 | Where `fortunex-docintel` lives: a `packages/` folder in this repository, used by the Hub as a pinned dependency (recommended), or its own repository | ERP lead | AI Platform Core |

---

## 12. Impact on Sprint 1

| Sprint 1 module | Status | Change for AI-native design |
|---|---|---|
| 1. Approval Engine | Done | Keeps human-only decisions (P3). Add the `ai.recommendation` card on the approval record when AI Platform Core lands. The engine already publishes `ApprovalStepActivated`, which is the trigger. No schema change |
| 2. Notification Framework | Done | Adds channels the AI needs: in-app, e-mail (Graph) and Teams (the Service Desk Teams adapter is ported here). The outbox also carries AI events (draft ready, budget alert) |
| 3. Attachment & Document Intake | Done | SHA-256 de-duplication, malware scan, content sniffing, Graph mailbox intake, reading with OCR and rule-based classification (the Hub's `detect` and `is_*` rules). `DocumentVersionProcessed` is the event the AI pipeline subscribes to. The intake tables are `core.document*` ([06 §7.18](06-mvp-database-design.md)), so `ai.inbound_document` (§8.2) is not needed: AI Platform Core adds `ai.extraction_run` against `core.document_version`. `AIProvenanceMixin` (§8.1) is implemented and first used on `core.document` |
| 4. AI Platform Core | Done | Built as designed, with three differences. The document types stay in `core.document_type`, so `ai.document_type` and `ai.buyer_format` are not needed yet. `ai.invocation` is not partitioned. Only L0 and L2 exist, and approval belongs to the draft: the owning module saves inside the approval decision. Still to come: the other Hub readers, evaluation harness, recommendations, Teams. Tables in [06 §7.19](06-mvp-database-design.md), guide in [AI Platform Core](../modules/ai-platform-core.md). First save target: **Buyer PO → Sale Order**, with the Merchandising module |
| 5. Numbering System | Planned | Drafts get no document number; the number is drawn when the module service creates the record on acceptance |
| 6. Role & Data Scope | [Step 1 of 5 built](../modules/role-and-data-scope.md) | Adds AI permissions: `documents.upload`, `ai.view_drafts`, `ai.review_<doc_type>`, `ai.manage_prompts`, `ai.manage_automation`, `ai.view_quality`. AI runs with the uploader's scope, or a service identity limited to its mailbox's companies |
| P2.2 Master data (parallel) | First part done | `core.party` carries `[AI]`; AI may only draft a party (L1) found in a document, never approve, merge or change codes. The duplicate check (name key, trigram, tax id) is what the AI pipeline calls before proposing a new party. Analysis in the [guide §1](../modules/master-data.md#1-ai-automation-analysis-adr-0002) |

Every later module (Party, Style, Sale Order, Costing…) is built with its AI automation analysis ([§9.1](#91-order-life-cycle-ai-automation-analysis)), `[AI]` columns, draft endpoints and review mode from the start. Roadmap item P2.16 keeps only the cross-cutting work: assistant in Teams, T&A risk prediction, and promotion of proven document types to L3.
