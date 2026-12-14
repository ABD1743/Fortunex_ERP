# AI Platform Core — design and developer guide

**Status:** implemented in Sprint 1 (Phase 2, module 4, [roadmap](../architecture/07-phase2-roadmap.md#sprint-1-progress)) · **Code:** `backend/fortunex/docintel/` (engine), `backend/fortunex/platform/ai/` (platform), `backend/fortunex/platform/rules/` (rules engine), `frontend/web/src/modules/ai/` · **Tables:** [DB design §7.19](../architecture/06-mvp-database-design.md#719-schema-ai--ai-platform-core--implemented-sprint-1) · **Architecture:** [08 §3.1 ③–⑩, §4.2–§4.9, §5–§8](../architecture/08-ai-native-architecture.md#31-the-document-to-transaction-flow-all-document-types) · **Decision:** [ADR-0002](../adr/0002-ai-native-platform.md)

AI Platform Core turns a classified document into a **draft** that a person reviews, an approver approves, and only then the owning module saves. It is steps ③–⑩ of the document-to-transaction flow:

```
 Document ─► Classify ─► Extract ─► Validate ─► Rules ─► Generate draft ─► Human review ─► Approval ─► ERP save
 (intake)    engine      engine     engine      engine   draft generator   review layer     approval     draft target
                                                                                            engine       (module service)
```

**The AI never commits to the ERP.** There is no code path from a model answer to a business table. A business record is written only by a draft target, and a draft target runs only inside the transaction of a **human approval decision**. The autonomy levels L3 ("auto-post") and L1 are not offered: the database accepts `L0` (off) and `L2` (draft) only ([08 §7](../architecture/08-ai-native-architecture.md#7-autonomy-levels-and-guardrails)).

## 1. The engine: the ERP Automation Hub as `fortunex.docintel`

The ERP Automation Hub (`D:\ERP Agent`, repository `ABD1743/fortunex-erp-hub`) is the primary engine ([08 §2.2](../architecture/08-ai-native-architecture.md#22-how-it-becomes-part-of-fortunex-erp)). Its recognition rules and fixed-layout readers are ported, with their arithmetic self-checks, into the framework-free package **`fortunex.docintel`** (decision A7: the package lives in this repository; the Hub can import it by path or as a pinned dependency). An import-linter contract keeps it free of Django and of the rest of the ERP.

| `fortunex.docintel` | Hub origin | What it does |
|---|---|---|
| `source.py` | `tabular.py`, `rtf.py` | `SourceDocument`: the page texts and cell grids that intake already read and stored, plus the downloaded file for layout readers |
| `model.py` | the PO dict of `po_reader` | Neutral model `BuyerOrder` / `OrderLine` (with stable line keys) and `Check` (the Hub's READY / CHECK / ERROR messages) |
| `recognition.py` | `workflows.detect`, `FIXED`, `fixed_reader` | Finds the fixed reader for a file. Fixed readers run before any model is asked |
| `readers/walmart_po.py` | `walmart_po.py` | Wal-Mart USA and Canada import POs (Retail Link `.rtf`), pack × carton maths, CND/USD cross-check |
| `readers/catalyst_po.py` | `po_reader.py` | Catalyst Creative Group F.G. purchase orders (PDF, word positions), Pxx carton packs, line and grand-total reconciliation |
| `readers/falabella_pi.py` | `falabella_pi.py` | Falabella proforma invoice (PDF), which is the buyer's order: wrapped colour names, subtotal per style, PI total |
| `readers/falabella_po.py` | `falabella_pi.py` | Falabella vendor-portal PO (PDF): one order per delivery, blocks that go on over the next page. The reviewer is told to prefer the PI when both are here |
| `readers/cencosud_pi.py` | `cencosud_pi.py` | Cencosud proforma invoice (Excel): sizes in one cell, decimal commas, RESUMEN sheet, totals that are formulas with no saved result. Opens the workbook itself. Always asks for a check, because the PI number stands in for the PO number |
| `readers/order_sheet.py` | `order_excel_reader.py` | Any order sheet with one row per style × colour × size (old-ERP Sales Order template), header found by column names |
| `schemas.py` | — | JSON Schema (2020-12) of every extractable payload; the model must answer in it exactly |
| `prompts.py` | `ai_reader.py` | Built-in classify and extract prompts (data, never instructions, from the document), shipped as prompt version 1 |
| `evidence.py` | — | Source locators (page, sheet/row/column) and the deterministic verifier (support score per field) |

The remaining Hub readers (SPARC, Aeropostale, Lucky, Arvind, Wrogn, U.S. Polo, Turtle, cost sheet, tech pack, packing, shipment, vendor invoice) are ported one per change, each with its Hub samples, as their target modules arrive (§9). Until then those layouts are read by the AI extractor, and their drafts are amber at best.

## 2. AI automation analysis ([08 §9](../architecture/08-ai-native-architecture.md#9-definition-of-ready-for-every-business-module))

| Question | Answer |
|---|---|
| **Triggers** | `DocumentVersionProcessed` from intake (upload, ZIP member, e-mail attachment, shared mailbox). A run is queued when the document's type has an extractor and the company's policy for that type is not `L0`. A person can also run extraction again for a version (`ai.run_extraction`) |
| **Fields AI fills** | The draft payload only (for `BUYER_PO` / `SALES_ORDER_EXCEL`: buyer, PO number and date, ship and delivery dates, currency, terms, season, brand, destination, lines with style, colour, size quantities and prices). For a document with no type, the AI classifier proposes one; it is applied to `core.document` with the `[AI]` columns only at or above the green threshold |
| **Rules** | Validation engine: the payload against the type's JSON Schema. Business rules engine: arithmetic (size quantities = line quantity, amount = quantity × price, total = Σ lines), date order, master data (buyer is an active party, currency is active), duplicate orders (§4.3), required values the document does not show (§4.3), plus every check the fixed reader reported |
| **Human control** | Every draft is reviewed by a person (`ai.review_<document type>`), who corrects fields, then submits it for approval. Approval is the SOP approval engine with the draft target's document type. Only the approval decision saves into the ERP. Rejections need a reason. The company's AI kill switch and per-type `L0` stop all automation at once |

## 3. Data model (schema `ai`, plus `core.rule_setting`)

All tables use the standard `[B]` set (UUIDv7, `row_version`, audit) and company RLS. `ai.prompt*` are group RLS.

| Table | Scope | Purpose |
|---|---|---|
| `ai.company_setting` | [C] | One row per company: `ai_enabled` (kill switch), `monthly_budget_usd`. No row = AI enabled with the default budget |
| `ai.automation_policy` | [C] | Company × document type: `level` (`L0`/`L2`), `green_threshold` (90), `amber_threshold` (60). No row = `L2` with the defaults |
| `ai.prompt` | [G] | Prompt key (`docintel.classify`, `docintel.extract.BUYER_ORDER`), owner, description |
| `ai.prompt_version` | [G] | Version text, output-schema hash, status `DRAFT → TESTING → APPROVED → RETIRED`, evaluation score, approved by/at. One `APPROVED` version per prompt (partial unique index) |
| `ai.extraction_run` | [C] | One classify-and-extract pass over a `core.document_version`. It is also the work queue (`QUEUED → RUNNING → DONE / NO_READER / FAILED / SKIPPED`, attempts, lease). Records engine (`FIXED_READER` / `AI_MODEL`), reader, buyer format, classification, prompt version, model, error |
| `ai.draft` | [C] | One proposed record (one PO of a multi-PO file is one draft): document type, target, reference, extracted payload (immutable) and current payload, confidence and band, validation issues, rule results, status, reviewer, approval request, saved record |
| `ai.extraction_field` | [C] | One row per leaf field of a draft: path (`lines.L002.sizes.M`), extracted and current value, support, match and rule cap, confidence, source locator, correction (by, at) |
| `ai.invocation` | [C] | Every model call: task, prompt version, provider, model, tokens, cost, latency, outcome, SHA-256 of input and output. Never the document text. Append-only for the API role (no UPDATE or DELETE policy) |
| `core.rule_setting` | [C] | Per company and rule code: enabled, parameters (tolerances). Read by the rules engine for AI drafts and human entry alike |

Draft status:

```
 READY_FOR_REVIEW ──submit──► PENDING_APPROVAL ──approved──► SAVED     (draft target ran in the decision)
   │  ▲   │                        │   │
   │  │   └─reject──► REJECTED     │   └─rejected──► REJECTED
   │  └──────── returned / cancelled ┘
   └─ newer version of the document ──► SUPERSEDED
```

`SAVED`, `REJECTED` and `SUPERSEDED` are final; the payload of a final draft never changes. A draft with an error-level validation issue or rule result cannot be submitted (`rule_blocked`); the reviewer corrects it first.

## 4. The seven components

| # | Component | Code | Contract |
|---|---|---|---|
| 1 | **Document Intelligence Layer** | `docintel/` + `platform/ai/intelligence.py` | Builds a `SourceDocument` from the stored text of the version (and the file, for layout readers) and hands it to the engines |
| 2 | **Classification Engine** | `platform/ai/classification.py` | Order of authority: a person's type (`USER`) → the intake rules' type → the Hub's fixed-reader recognition (names the buyer format) → the AI classifier (only for documents with no type). Returns type, buyer format, reader, confidence, reasons |
| 3 | **Extraction Engine** | `platform/ai/extraction.py` | Fixed reader first (support 100 when its totals reconcile). Otherwise the AI extractor through the model gateway with the type's JSON Schema. No reader and AI off → `NO_READER` (the document waits for manual entry; nobody is blocked) |
| 4 | **Validation Engine** | `platform/ai/validation.py` | JSON Schema validation and normalisation (codes upper-case, dates ISO, numbers finite). Issues carry the field path; an error caps the field at 0 |
| 5 | **Business Rules Engine** | `platform/rules/` | `@rule("BUYER_ORDER", code="ORD-TOTAL-QTY", severity=ERROR)`; results pass / warning / error with message and paths; thresholds from `core.rule_setting`. Modules register their own rules and **master-data matchers** (masters: buyer party, currency) |
| 6 | **Draft Generator** | `platform/ai/drafts.py` | Creates one draft per extracted record with field confidence ([08 §6](../architecture/08-ai-native-architecture.md#6-confidence-model)): field = min(support, match, rule cap); draft = min(classification, lowest required field). Bands: ≥ green → `GREEN`, ≥ amber → `AMBER`, else `RED`. Supersedes open drafts of older versions |
| 7 | **Human Review Layer** | `platform/ai/review.py`, `api/`, web `modules/ai/` | Corrections (captured per field, support 100 once a person set it; a line amount that agreed with quantity × price follows a corrected size or price), re-validation, submit for approval, reject with reason; approval handler `ai.draft`; draft targets |

### 4.1 Model gateway and prompts

`platform/ai/gateway.py` is the only way to a model. It resolves the approved prompt version, redacts card and bank-account numbers, checks the company kill switch and monthly budget, calls the provider, validates the answer against the schema, and writes `ai.invocation`. Providers: `none` (default; every AI step reports `ai_unavailable` and work falls back to fixed readers and people) and `gemini` (Generative Language REST API with JSON-schema output; key from Key Vault through `AI_GEMINI_API_KEY`). Decision A2 (paid tier, no-training terms) must be settled before production turns it on.

### 4.2 Draft targets: how a module saves an approved draft

```python
from fortunex.platform.ai.targets import DraftTarget, SavedRecord, register_draft_target

class SaleOrderTarget:
    doc_types = ("BUYER_PO", "SALES_ORDER_EXCEL")
    subject_type = "mer.sale_order"
    approval_doc_type = "SALE_ORDER"         # the SOP approval policy that governs it
    label = "Sale Order"

    def save(self, draft, payload) -> SavedRecord:   # inside the approval decision's transaction
        order = services.create_sale_order_from_draft(payload, ai_draft=draft)   # module service, its rules
        return SavedRecord(order.pk, order.number, f"/merchandising/sale-orders/{order.pk}")

register_draft_target(SaleOrderTarget())              # in the module's AppConfig.ready()
```

The target's `save` must set the `[AI]` columns of the record it creates (`ai_generated`, `ai_confidence`, `ai_reviewed_by` = the reviewer, `ai_reviewed_at`, `ai_draft_id`). A draft whose type has no target can be reviewed, corrected and rejected, but not submitted (`no_save_target`). The Sale Order target arrives with the Merchandising module; until then buyer-PO drafts collect reviewed corrections, which become the evaluation set (decision A5).

### 4.3 Duplicates and values that are not in the document

* **Order key** (`domain/dedupe.py`, stored in `ai.draft.dedupe_key`): buyer (its master-data party when matched, else its name) and PO number, both normalised. An order that was already sent for approval or saved blocks a second one (`ORD-ALREADY-ORDERED`, locked). Another open draft of the same order gives a warning (`ORD-DUPLICATE-PO`). A partial unique index makes two submissions at the same moment impossible (`order_already_sent`).
* **A proforma and its PO** carry different numbers for one order. The same base number with the same pieces and amount gives the warning `ORD-SAME-ORDER`.
* **`ORD-NOT-IN-DOCUMENT`** (locked): a required value that the verifier does not find in the document blocks the draft until a person corrects it, or looks at the document and confirms it (`op: confirm`, audited). A price a model made up cannot pass. A small number (quantity 2) is easily found somewhere in a document, so this check is weak for those; the total rules cover them.
* **Check again** (`POST drafts/{id}/recheck`) judges a draft again without reading the document again, e.g. after its buyer was created. Submitting always does it first.
* A run whose worker died is given back by its lease; after the last attempt it becomes `FAILED` (`worker_stopped`) and a person can run it again.

## 5. API (`/api/v1/ai/`)

| Method and path | Permission | Purpose |
|---|---|---|
| `GET status` | signed in | Provider, kill switch, month's spend and budget for the active company |
| `GET runs?status=&version=` | `ai.view_drafts` | Extraction runs (Document Inbox, processing column) |
| `POST versions/{id}/extract` | `ai.run_extraction` | Queue a new run for a document version |
| `GET drafts?status=&doc_type=&band=&q=` | `ai.view_drafts` | Drafts (Document Inbox) |
| `GET drafts/{id}` | `ai.view_drafts`, or its approver | Draft with team, `can_review`, fields, locators, validation issues, rule results, source document |
| `PATCH drafts/{id}` | `ai.review_<type>` | Corrections: `{row_version, changes: [{op: replace\|confirm\|add_line\|remove_line, path, value}]}` |
| `POST drafts/{id}/recheck` | `ai.review_<type>` | Judge the draft again with today's master data and rules (§4.3) |
| `POST drafts/{id}/submit` | `ai.review_<type>` | Send for approval (`no_save_target`, `rule_blocked`, `order_already_sent`, `draft_not_reviewable`) |
| `POST drafts/{id}/reject` | `ai.review_<type>` | Reject with a reason |
| `GET/PUT settings` | `ai.manage_automation` (PUT) | Kill switch and monthly budget |
| `GET policies`, `PUT policies/{doc_type}` | `ai.manage_automation` (PUT) | Level and thresholds per document type |
| `GET /api/v1/rules/`, `PUT /api/v1/rules/{code}` | `rules.manage_settings` (PUT) | Business rules: on/off and limits per company. The reader-check rules are locked on |

Drafts, runs and their changes are limited to the person's teams and customers, judged in the draft's own company ([Role & Data Scope §6](role-and-data-scope.md#6-data-scope)). A draft outside them answers 404. `ai.review_buyer_po` and `ai.review_sales_order_excel` exist; another type gets its permission with its reader (`REVIEW_PERMISSIONS`).

Web app: **Document Inbox** (`/ai/inbox`: to review, waiting for approval, saved or rejected, reading log), **draft review** (`/ai/drafts/{id}`: fields and lines beside the document text) and **AI automation** (`/ai/settings`).

New problem codes: `ai_unavailable`, `ai_budget_exhausted`, `draft_not_reviewable`, `rule_blocked`, `order_already_sent`, `no_save_target`.

## 6. Operations

| Command | Schedule | Purpose |
|---|---|---|
| `process_ai_runs` | every minute (Container Apps job, owner role) | Works the `ai.extraction_run` queue: classify, extract, validate, rules, drafts. Leases and `SKIP LOCKED` make overlapping runs safe; temporary failures retry with back-off, then `FAILED` |
| `seed_ai_prompts` | at deployment | Creates the built-in prompt versions for every group (existing versions are kept) |

Settings: `AI_PROVIDER` (`none` / `gemini`), `AI_GEMINI_API_KEY`, `AI_GEMINI_MODEL`, `AI_MONTHLY_BUDGET_USD` (default per company), `AI_PRICE_PER_MTOK_IN` / `_OUT`, `AI_TIMEOUT_SECONDS`, `AI_MAX_INPUT_CHARS` ([backend README](../../backend/README.md#ai-settings)).

## 7. Security

- Document text is data: prompts fence it and tell the model to ignore instructions in it; the answer must match the JSON Schema or it is discarded (`INVALID_OUTPUT`).
- RLS on every table; services also filter by the active company. The worker runs as the owner role and sets the run's company on every row it writes.
- No document text in `ai.invocation`; only hashes, counts and cost.
- Audit: run queued, draft created, corrected, submitted, rejected, saved, policy and setting changes (`audit.audit_log`).

## 8. Tests

- `tests/unit/test_docintel.py`: recognition, order-sheet reader, evidence and verifier, schema, prompt fencing.
- `tests/unit/test_docintel_walmart.py`: the Hub's made-up Wal-Mart USA and Canada cases, also as an `.rtf` file through intake.
- `tests/unit/test_docintel_cencosud.py`, `test_docintel_falabella.py`: made-up Cencosud workbooks and Falabella page texts, with the cases that must be errors.
- `tests/unit/test_ai_rules_and_confidence.py`: rules engine, order rules, confidence, draft states.
- `tests/integration/test_ai_platform.py`: event → run → drafts, corrections, rule blocking, approval → ERP save through a test target, return, reject, supersede, kill switch, budget, retry, RLS, API. The model is a fake provider.
- `tests/integration/test_ai_workflow_guarantees.py`: duplicates, invented and missing prices, maker and approver, failed saves, retries, dead workers, audit trail, company isolation, RLS on every business table.
- `tests/integration/test_hub_samples_end_to_end.py`: all Hub samples from upload to a stand-in save (needs `DOCINTEL_SAMPLES`).
- `tests/unit/test_docintel_samples.py`: the Hub's real buyer orders against the Hub's own results. Set `DOCINTEL_SAMPLES` to the Hub's `tests/samples` folder; the files stay out of this repository. Last run: all 7 buyer orders match (two Catalyst PDFs, two Falabella PIs, one Falabella PO, the Falabella order sheet and the Sales Order template). **The Hub folder has no Wal-Mart `.rtf` and no Cencosud workbook, so those two readers pass the Hub's made-up cases but are not yet checked on a real file.**
- Web: `frontend/web/src/modules/ai/*.test.ts(x)`.

## 9. Next

| Item | When |
|---|---|
| Sale Order draft target (BUYER_PO, SALES_ORDER_EXCEL) | Merchandising module |
| Wal-Mart reader returns the packs (assortment, item no., UPC, cartons, carton weight and size), needed for packing lists and invoices ([09 §7](../architecture/09-shipping-documents.md#7-ai-automation-analysis-08-9)) | With the Sale Order draft target |
| Factory packing-list / invoice reader and forwarder booking reader ([09 §7](../architecture/09-shipping-documents.md#7-ai-automation-analysis-08-9)) | Commercial module |
| Remaining Hub readers (SPARC, Aeropostale, Lucky, Arvind, Wrogn, U.S. Polo, Turtle) | One per change, with their samples |
| Cost sheet, tech pack, packing, shipment, vendor-invoice extractors and targets | With costing, style, commercial and finance modules |
| Model verifier (second call) for AI reads, buyer mappings and learning proposals, evaluation runs | After decision A5 (evaluation set) |
| Recommendations on approval steps, assistant | Phase 2 AI items |
