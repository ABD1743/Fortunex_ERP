# Attachment & Document Intake — design and developer guide

**Status:** implemented in Sprint 1 (Phase 2, module 3, [roadmap](../architecture/07-phase2-roadmap.md#sprint-1-progress)) · **Code:** `backend/fortunex/platform/documents/` · **Tables:** [DB design §7.18](../architecture/06-mvp-database-design.md#718-schema-core--documents-and-intake--implemented-sprint-1) · **Architecture:** [08 §3.1 ①–②, §4.1](../architecture/08-ai-native-architecture.md#41-document-intake)

Every file that enters Fortunex ERP comes through this module: a buyer PO dropped on the Upload Center, a cost sheet attached to a record, a ZIP of tech packs, or an e-mail that arrives in a shared mailbox. The module:

- checks the file;
- stores it once, privately;
- scans it for malware;
- reads its text, using OCR when the pages are scanned;
- recognises what kind of document it is;
- keeps every version.

It is steps ① **Intake** and ② **Classify** of the document-to-transaction flow. AI Platform Core (module 4) continues from here with ③–⑥: read into the neutral document model, extract, verify and draft.

The recognition rules are the ERP Automation Hub's (`D:\ERP Agent`, `workflows.detect` and the `is_*` recognisers of each reader), rewritten as one scored, explainable classifier. AI Platform Core adds the Hub's fixed-layout readers as `fortunex-docintel`, and a Gemini classifier for files the rules cannot place. The rules always run first.

## 1. AI automation analysis (required by [08 §9](../architecture/08-ai-native-architecture.md#9-definition-of-ready-for-every-business-module))

### 1.1 The four questions for the module

| Question | Answer |
|---|---|
| **Triggers** | Every file received: web upload (Upload Center, record attachments), ZIP members, attachments of uploaded e-mails (`.eml`, Outlook `.msg`), and attachments of e-mails in shared mailboxes read through Microsoft Graph |
| **Fields AI fills** | Only the **document type** (with confidence and reasons) and **candidate references** (PO, invoice, container, style numbers) used for duplicate warnings. In this module they come from deterministic rules, so `ai_generated` is false. When the module-4 AI classifier decides a type, `core.document` records it with the `[AI]` columns (`ai_generated`, `ai_confidence`, `ai_reviewed_by`, `ai_reviewed_at`). Business data (orders, prices, quantities) is **never** extracted here |
| **Rules** | File validation (extension, real content type, size, emptiness, encryption, ZIP bombs), malware scan before anyone can download or read the file, exact-duplicate detection by SHA-256, possible-duplicate detection by shared references, confidence threshold for automatic typing |
| **Human control** | A person confirms the type whenever confidence is below the threshold or rules disagree; a person decides what happens to a possible duplicate; infected files are never readable by anyone; nothing in this module creates or changes a business record. Every later step that does (Sale Order, costing, invoice…) goes through a draft that a person accepts ([08 §5](../architecture/08-ai-native-architecture.md#5-draft-lifecycle)) |

### 1.2 Analysis per document type

Detection is what this module does. Extraction strategy, validation rules, ERP mapping and human review describe what module 4 and the owning business module do with the classified document; they are recorded here so that each type has one definition of ready.

| Type (code) | Detection logic (this module) | Extraction strategy (module 4) | Validation rules | ERP mapping | Human review |
|---|---|---|---|---|---|
| **Buyer PO** (`BUYER_PO`) | PDF/RTF/Word/image text with a PO title (`PURCHASE ORDER`, `P.O. #`, `ORDER NO.`) and order evidence (quantity, delivery/ship date, style). Known buyer layouts lift confidence and name the format: Wal-Mart (`IMPORT PURCHASE ORDER`), SPARC/Aeropostale (Infor Nexus), Lucky Brand, Arvind, Wrogn, Turtle, Falabella. A buyer **proforma invoice** (Falabella, Cencosud) is a PO | Fixed-layout Hub reader for known formats (no AI, totals reconciled); otherwise Gemini with the `BuyerOrder` schema and a field-level verifier | Line quantities sum to the document total; ship dates after the PO date; one currency; sizes from the buyer's size range; PO number unique per buyer (warning on re-send) | `mer.sale_order` + deliveries + colour/size breakdown, buyer → party, buyer style → `mer.style` | Always: draft Sale Order reviewed by the merchandiser; SOP approval by BH/MM. Prices are never guessed |
| **Sales Order Excel** (`SALES_ORDER_EXCEL`) | Spreadsheet with a header row holding style + quantity + (size or colour) and at least four order columns (PO, style, colour, size, qty, price, dates). Not a barcode/UPC label list (UPC columns without a PO), not a commercial invoice (title `COMMERCIAL INVOICE`), not a packing list (carton numbers, or net and gross weights) | Column mapping by header names (Hub `order_excel_reader`), one order per buyer PO | As Buyer PO; blank styles or zero quantities rejected per row | Same as Buyer PO | Same as Buyer PO |
| **Cost Sheet** (`COST_SHEET`) | `COST BREAKDOWN` (CBD) in the first rows, an LDP sheet with fabric/trim sections, or old-ERP `QUOTATION/COSTING ENTRY` | Hub `costing_reader` (CBD, LDP, old ERP); AI only for unknown layouts | Lines reconcile to the sheet total; FOB = sum of sections; consumption > 0; one version chosen when several | Order costing (fabric, trims, CM, wash, overheads) | Always: costing draft reviewed; SOP approval BH/MM → Management. CM/WASH and shared-cost sheets left to a person |
| **Tech Pack** (`TECH_PACK`) | Style identifier (`STYLE #`, `STYLE NO`, `PRODUCT NUMBER`, `PLM PRODUCT`, `SEASON/YEAR`) together with fabric, colourway, BOM or season evidence; graphic packs read through OCR. Not a barcode/UPC list or a fabric booking | Hub `techpack` (six layouts) → style, colourways, BOM, measurements | Style and season present; colourways not empty; measurements numeric | `mer.style`, sample, BOM draft for the material owner | Style creation reviewed by merchandising; BOM lines prepared, never entered automatically |
| **Packing Instruction** (`PACKING_INSTRUCTION`) | `PACKING INSTRUCTION`, `PACKING DETAILS` or `VENDOR PACK` in the first rows, or in the file name | Hub `packing_reader` | Pack ratio sums to the carton quantity; carton dimensions present | Style packing / order pack ratio | Reviewed by merchandising before use |
| **Factory Invoice** (`FACTORY_INVOICE`) | `COMMERCIAL INVOICE` title where the shipper / manufacturer is a factory and the applicant is Fortunex, also when it quotes the number of a proforma | Hub `vendor_invoice_reader` | Invoice total = Σ lines; quantities ≤ shipped; PO and SC numbers known; invoice number unique per factory | Vendor invoice draft (Finance) | Always: accounts review; payment approvals (Accounts Head → Management) |
| **Shipment Advice** (`SHIPMENT_ADVICE`) | Spreadsheet with a container-number column (`CONTAINER`, `CNTR`) and a `SEAL` column in the same header row; container numbers match `AAAA1234567` | Hub `shipment_reader` | Container number check digit; seal present; quantities match invoices | Shipment / CDN draft | Commercial reviews; nothing is sent to forwarders automatically |
| **Commercial Documents** (`COMMERCIAL_DOCUMENT`) | Bill of lading, FCR, letter of credit, certificate of origin, GSP/Form A, inspection certificate, beneficiary certificate, insurance certificate, packing list, and Fortunex's own commercial invoice | Indexed for search and linked to the shipment; detailed extraction is planned per document with the Commercial module | Required documents per LC present before negotiation (Commercial module) | Attachment of the shipment / export file | Always human; bank and buyer submissions are people-only ([08 §7](../architecture/08-ai-native-architecture.md#7-autonomy-levels-and-guardrails)) |
| **Other** (`OTHER`) | Nothing matched with enough confidence | — | — | Plain attachment | The uploader chooses a type or leaves it as Other |

Confidence comes from scored evidence (a title, a header row, a known layout and so on), not from a single keyword. The best type wins when it scores at least **0.70** and leads the runner-up by **0.15**. Otherwise the version goes to **Needs review** with both candidates and their reasons, so a person decides quickly.

## 2. How it works

```
 sources                         intake (API transaction)                               processing queue (worker)
 ───────                         ────────────────────────                               ─────────────────────────
 Upload Center (drag & drop) ─┐  validate: extension, real type (magic bytes),          SCAN     Defender for Storage verdict
 record attachment ───────────┼► size, empty, encrypted, name                          │         (prod) or ClamAV (local)
 new version of a document ───┤  SHA-256 while streaming to a temp file                 │  infected → INFECTED, never readable
 Graph mailbox job ───────────┘  exact duplicate in the company? → DUPLICATE item       ├► UNPACK  ZIP / .eml / .msg → child files,
                                 store once per group (content-addressed blob)          │         each one a new intake item
                                 core.document + document_version RECEIVED              ├► READ    text per page / sheet;
                                 core.document_job SCAN PENDING                         │         OCR for images and scanned pages
                                                                                        └► CLASSIFY scored rules → type, confidence,
                                                                                                  reasons, references; possible
                                                                                                  duplicates → READY / NEEDS_REVIEW
                                                                                                  event DocumentVersionProcessed
                                                                                                  (AI Platform Core subscribes)
```

- **Processing queue.** It is a PostgreSQL table, `core.document_job`, with one row per stage of each version. The worker (`manage.py process_documents`, a Container Apps job started every minute that keeps working for up to 55 seconds) claims due jobs with `FOR UPDATE SKIP LOCKED`.
- **Leases.** It marks each claimed job RUNNING with a 15-minute lease, does the work **outside** a database transaction, then records the result. A job whose worker died is claimed again when its lease expires.
- **Retries and outcomes.**
  - Retries come after 1, 5, 15, 60 and 240 minutes, at most 6 attempts, then FAILED.
  - A Defender verdict that is still pending is retried every minute for 30 minutes.
  - A failed job can be retried from the queue screen.
- **No Celery and no Redis.** These are the same guarantees as the notification outbox ([notification guide §2](notification-framework.md#2-how-it-works)).
- **Storage.** Blobs are content-addressed (`sha256/ab/abcdef…`) in a private container. The same file uploaded to two companies is stored once and scanned once; each company gets its own document. Text read from the file is kept beside it as JSON (`derived/<sha256>/text.v1.json`); module 4 reads that rather than parsing the file again.
- **Downloads** stream through the API from a signed link that expires after 5 minutes and is bound to one version. Storage has no public access. Only files scanned CLEAN can be downloaded or read.

## 3. Validation (`domain/rules.py`)

| Check | Rule |
|---|---|
| Allowed files | PDF; Excel `.xlsx .xlsm .xls`; Word `.docx .doc`; `.csv`; `.rtf`; `.zip`; e-mail `.eml .msg`; images `.jpg .jpeg .png .tif .tiff .bmp .heic .heif` |
| Real content | The extension must match the magic bytes. Examples: `%PDF`; a ZIP container whose parts say Excel or Word; an OLE2 compound file whose streams say workbook, Word document or Outlook message; `{\rtf`; image signatures. CSV must be text. An `.exe` renamed `.pdf` is refused |
| Size | Empty files refused; 100 MB per file (`DOCUMENT_MAX_FILE_MB`); 20 files and 250 MB per upload request (`DOCUMENT_MAX_REQUEST_MB`, checked from `Content-Length` before anything is written to disk: 413) |
| Encrypted | Password-protected PDF and Office files are refused with "save a copy without the password" |
| Archives | At most 1,000 members and 1 GB unpacked; a member that unpacks to more than 200× its packed size is refused (ZIP bomb); one level of nested ZIP; hidden files and `__MACOSX` ignored; names cleaned (no paths) |
| Macros | `.xlsm` is accepted because buyers send it. Macros are never run: files are only read as data |
| Names | Paths stripped, control characters removed, 200 characters at most; the original name is kept for display only. Storage keys never use it |

## 4. Using it from a business module

```python
from fortunex.platform.documents import services as documents

# attach a file to a record (e.g. in a Sale Order view)
result = documents.receive_upload(
    files=[uploaded_file],                       # Django UploadedFile objects
    subject=documents.Subject("mer.sale_order", sale_order.pk),
)

# the module's own document list
documents.documents_for("mer.sale_order", sale_order.pk)

# react when a version has been read and classified (AI Platform Core does this)
from fortunex.platform.documents.events import DocumentVersionProcessed
from fortunex.shared_kernel.application.events import subscribe
subscribe(DocumentVersionProcessed, on_processed)
```

A subject type must be registered with `documents.register_subject(subject_type, label, can_attach)` by the module that owns it, so a document can only be linked to records that exist and that the user may change.

## 5. API (`/api/v1/documents`)

| Method and path | What |
|---|---|
| `GET types` | Document types (code, name, whether auto-detected) |
| `POST intake` | multipart `files` (1–20), optional `doc_type`, `subject_type`, `subject_id`, `comment`, `business_team_id` (left out: your only team) → the intake batch with one result per file: `ACCEPTED`, `DUPLICATE` (with the existing document, when you may see it), `REJECTED` (with the reason) |
| `GET intake` | My recent uploads, newest first (`?all=true` with `documents.manage`) |
| `GET intake/{id}` | One upload with its items and their processing state |
| `GET ?doc_type=&status=&search=&needs_review=&page=` | Documents you may see in the active company (`team=` id or `NONE`; `doc_type=NONE`: not typed yet; `search` matches title, file name or a reference). `?subject_type=&subject_id=` lists the documents of one record |
| `GET {id}` | A document with its team, versions, classification, reasons, references and `allowed_actions` |
| `PATCH {id}` | Title, the confirmed type (`doc_type`) or the team (`business_team_id`), with `row_version` |
| `POST {id}/versions` | Upload a new version (multipart `file`, `comment`) |
| `POST {id}/archive` | Archive a document (`row_version`) |
| `POST versions/{id}/download-link` | A 5-minute signed link (CLEAN files only) |
| `GET versions/{id}/text` | The extracted text, first 200,000 characters (CLEAN files only) |
| `POST versions/{id}/retry` | Re-queue a FAILED version (its uploader or `documents.manage`) |
| `GET queue?status=` | Processing jobs (`documents.manage`) |
| `GET files/{token}` | The file of a signed link, without a bearer token: attachment, `nosniff`, sandbox CSP, `no-store`. An expired link answers 403, a forged one 404 |

**Who sees what.** `documents.view` on the documents of the person's teams or customers, everyone's own uploads, and what they approve; everything else answers 404. Changes need `documents.upload` or `documents.manage`. The rules, and how a document gets its team, are in [Role & Data Scope §6](role-and-data-scope.md#6-data-scope).

## 6. Web screens

- **Upload Center** (`/documents/upload`): drag and drop, or browse. Each file shows a progress bar, then its result (accepted, duplicate with a link, rejected with the reason). Below it are my recent uploads with live processing state.
- **Documents** (`/documents`): filter by type, team and status, and search by name or reference.
- **Document** (`/documents/:id`):
  - type and confidence, with the reasons and the references found;
  - "Change type";
  - versions with status, size, uploader and download;
  - "Upload new version";
  - extracted text preview.
- **Processing queue** (`/documents/queue`): jobs by status, retry failed ones. Needs `documents.manage`.

## 7. Security design

| Threat | Control |
|---|---|
| Malware uploaded and opened by staff | Every file is scanned before it can be downloaded, read or unpacked. In Azure this is **Microsoft Defender for Storage** on-upload malware scanning, with the verdict read from the blob index tag; locally it is ClamAV (`clamd`, `INSTREAM`). INFECTED files are never served, and the uploader is told by a mandatory notification. Production refuses to start without a scanner |
| Disguised executables, parser exploits | Magic-byte checks against the extension. Files are parsed only by pure data readers (pdfplumber, openpyxl read-only, xlrd, python-docx, olefile, the stdlib e-mail parser). Nothing is executed, macros included. Pillow decompression-bomb limits apply. Parsing runs in the worker, never in the API request |
| ZIP bombs, oversized input | Member count, unpacked size and ratio limits; one nesting level; streamed reads; row, page and character caps on text |
| Path traversal, header injection | Storage keys are hashes, never names. Download names are sanitised and sent as RFC 6266 `filename*`, with `X-Content-Type-Options: nosniff`, `Content-Security-Policy: sandbox` and `Content-Disposition: attachment` |
| Cross-company access | Company RLS on documents, versions, batches, items and jobs. Stored files are group-scoped, so content is shared only by hash. Signed download links are bound to one version and expire in 5 minutes |
| Data exposure in storage | Private container without anonymous access. The storage account accepts traffic only from the application subnet. Access is by the managed identity (Storage Blob Data Contributor); no keys or SAS in configuration |
| E-mail content as instructions | Sender, subject and body are stored as context only. They are never used as commands ([08 §4.1](../architecture/08-ai-native-architecture.md#41-document-intake)). Mailbox access is `Mail.Read` restricted to the intake mailboxes by an Exchange application access policy |
| Audit | Documents, versions, stored files and type changes are audited automatically. Jobs and intake items are operational logs |

## 8. Configuration

| Setting | Meaning |
|---|---|
| `DOCUMENT_STORAGE` | `local` (folder `DOCUMENT_LOCAL_ROOT`, development) or `azure` |
| `DOCUMENT_STORAGE_ACCOUNT_URL`, `DOCUMENT_CONTAINER` | Blob account URL and container (Azure) |
| `DOCUMENT_SCANNER` | `defender` (Azure), `clamd` (`CLAMD_HOST`, `CLAMD_PORT`) or `none` (development only; production refuses it) |
| `DOCUMENT_OCR` | `azure` (`DOCUMENT_OCR_ENDPOINT`, Azure AI Document Intelligence `prebuilt-read`) or `none` (scanned pages are reported as needing OCR) |
| `DOCUMENT_MAX_FILE_MB` | Per-file limit, default 100 |
| `DOCUMENT_MAX_REQUEST_MB` | Whole upload request, default 250 (bounds the API container's temporary disk) |
| `DOCUMENT_MAILBOXES` | `mailbox@domain=COMPANY_CODE`, comma-separated; empty disables mailbox intake |

## 9. Later

- Thumbnails and inline PDF preview.
- Hot → cool → archive storage lifecycle.
- Retention per document type (commercial documents for at least 8 years).
- Purge of rejected files after 180 days, keeping hashes ([08 §8.3](../architecture/08-ai-native-architecture.md#83-retention)).
- Teams and portal intake.
- Business-team scoping of documents (Role & Data Scope module).
