# AI Platform integration report

**Date:** 13 December 2026 · **Base:** commit `993182d` plus the uncommitted changes described here · **Scope:** AI Platform Core, document intake, approvals, the ERP Agent (`D:\ERP Agent`) and the local demo

## Verdict

**AI Platform Core is ready for the first business module, Sale Order, to be connected to it. It is not ready for production, and an approved order cannot be saved into the ERP today, because no module owns that record.**

| Question | Answer |
|---|---|
| Can real buyer POs become checked drafts? | Yes, for the layouts with a reader. All 10 orders in the sample files match the PDFs and workbooks in pieces and amount |
| Can an approved draft become an ERP record? | **No.** Submitting returns `no_save_target`. The save path is proven only with a stand-in in tests |
| Is the ERP Agent fully integrated? | **No.** 6 of its buyer-order readers are in; 7 buyer layouts, 5 other extractors and its learned corrections are not |
| Can the live AI model be trusted? | **Not known.** Gemini was never called; only its error handling and safeguards are tested, with a fake model |
| Does it run on the demo laptop? | Yes, with one command, without Azure or Docker |

## 1. Completed capabilities

Each was checked by running it, on real documents where they exist.

- **Intake**: upload, duplicate files, ZIP and e-mail members, reading, classification, retry.
- **Classification** of the 43 sample files: 40 documents, 2 exact duplicates, 1 empty file refused. Of the 40, 24 got a type and 16 wait for a person to choose.
- **Extraction** by fixed readers for Catalyst, Falabella PI and PO, and the order sheet. The Wal-Mart and Cencosud readers pass made-up cases only.
- **Rules**: totals, pack conversion, prices, dates, buyer and currency in master data, duplicates, values missing from the document.
- **Human review**: correct, confirm, check again, reject, submit. The person who submits can never approve.
- **Approval engine**, notifications and audit trail around all of it.
- **Company separation** in the API and in PostgreSQL.
- **Local demo** (§8).

### The ten workflow guarantees

| # | Guarantee | Result | Evidence |
|---|---|---|---|
| 1 | Extracted values match the source | Pass, after one fix (D1) | §6 |
| 2 | Quantities and totals correct | Pass | 10 of 10 orders; printed totals agree wherever the document prints them |
| 3 | Pack and piece conversion correct | Pass | Catalyst: cartons × pack = pieces, carton price ÷ pack = unit price, on every line |
| 4 | AI never invents a missing price | Pass, after a fix (D5) | A missing price stays empty and blocks. A price that is not in the document blocks until a person corrects or confirms it. Tested with a fake model, not with Gemini |
| 5 | Duplicate transactions blocked | Pass, after a fix (D4) | Same order from another file, the same document read again, two submissions at the same moment |
| 6 | Failed processing can be retried | Pass, after a fix (D6) | Outage, then one draft; a worker killed during a run; a save that fails rolls back |
| 7 | Nothing committed before approval | Pass, **with a stand-in target** | The stand-in holds nothing until the approval decision |
| 8 | All actions audited | Pass | Created, corrected, confirmed, rechecked, submitted, saved and rejected, each with its actor |
| 9 | No leak between companies | Pass | API: 404 for the other company. Database: every business table has row-level security |
| 10 | Repeating creates no duplicates | Pass | All 43 files uploaded twice to the running demo: 42 duplicates, 1 refused, no new document, run or draft |

### Defects found and fixed

Every fix has a regression test. No security control was removed, and no ERP Agent file was changed.

| # | Defect | Effect before the fix |
|---|---|---|
| D1 | The Falabella PI reader took the wrapped words "Not Applicable" as part of a colour | An order line for a colour that does not exist. The ERP Agent has the same fault |
| D2 | A container packing list was read as a sales order | 18 false order drafts from one file |
| D3 | A factory invoice that quotes a proforma number was typed as a buyer PO, also when it says "FOR ACCOUNT & RISK OF"; UPC and fabric-booking lists were typed as tech packs | Wrong type, wrong queue |
| D4 | Nothing stopped a second draft of an order that was already sent or saved | The same order could have been entered twice |
| D5 | A required value the verifier could not find in the document only lowered the confidence | A made-up price could have been submitted |
| D6 | A run whose worker died on its last attempt stayed "running" for ever (AI and document queues) | The document was stuck, with no message |
| D7 | A blocked draft could not be judged again after its buyer was created | The order had to be read again |
| D8 | Sizes, and after a re-check also the order's fields, appeared in the database's order | Confusing review screen |
| D9 | The company name in the top bar was unreadable for people with one company | Display only |
| D10 | No way to run the system without Microsoft sign-in, and every permission refused | No local demo possible |

## 2. Partially completed capabilities

| Capability | Works | Open |
|---|---|---|
| Wal-Mart `.rtf` and Cencosud readers | The ERP Agent's made-up cases pass | No real file to check them on |
| AI classification and extraction (Gemini) | Gateway, schema check, budget, kill switch, redaction, prompt fencing | Never called with a real key; accuracy unknown; decision A2 (paid tier, no-training terms) open |
| PI and PO of one order | Warning when number base, pieces and amount agree | The buyer's different names are not linked ("Falabella Chile" and "FALABELLA RETAIL S.A."), so it warns and does not block |
| "Value is in the document" check | Strong for prices, totals, numbers and names | Weak for small quantities, which occur in any document; the total rules cover them |
| Cost sheets, tech packs, packing instructions, shipment advice, factory invoices | Recognised and stored | No extraction |
| Scanned documents | Marked as needing OCR | OCR needs Azure Document Intelligence; not tested. One sample (`SMART SOLUTION …pdf`) waits for it |

## 3. Missing capabilities

Compared with the ERP Agent:

| Area | In the ERP Agent, not in `fortunex.docintel` |
|---|---|
| Buyer-order readers | SPARC, Aeropostale, Lucky, Arvind, Wrogn, Turtle, U.S. Polo |
| Other extractors | Cost sheet (CBD, LDP, old ERP), tech pack, packing instruction, shipment advice, factory invoice; BOM preparation |
| Buyer-specific rules | The rules inside those readers. Those of the 6 ported readers are in |
| Validation | Check that style, colour, size and term codes exist: needs the Style and master lists of the Merchandising module |
| Correction memory | Learned mappings per buyer (customer, style, colour, size, term). Corrections are recorded here per field, but nothing is learned from them |
| Duplicate prevention | Covered here for orders. Not for invoices, shipments and cost sheets, which have no drafts yet |
| Sample coverage | No real file for Wal-Mart or Cencosud, nor for any reader that is not ported |

In the ERP itself: **Sale Order module**, **Role & Data Scope module**.

## 4. Tests passed and failed

Final run on this PC, after all changes:

| Check | Result |
|---|---|
| GitHub CI on `993182d` (last push) | **Passed**: backend, web, Bicep compile and lint |
| GitHub CI on the changes in this report | **Not run**: not pushed |
| Backend tests with the sample documents | **483 passed, 0 failed** |
| Backend tests without samples (as CI runs them) | 475 passed, 2 skipped (they need the samples) |
| PostgreSQL integration tests (part of the above) | 121 test cases, all passed |
| Web tests | **74 passed, 0 failed** |
| Web type check, lint, build; `npm audit` (production packages) | Clean; 0 known vulnerabilities |
| `manage.py check` | No issues |
| `check --deploy`, production settings | 2 warnings, explained in §7 |
| Ruff, mypy, 7 architecture contracts, OpenAPI validation | Clean |
| Migrations match the models | Yes |
| Azure Bicep | Compiled by CI only; the tools are not on this PC. Never deployed |

During the audit, new tests failed and exposed D3 ("& RISK"); one existing fixture contradicted its own fake answer and was corrected. An earlier statement that the Azure templates had never been compiled was wrong: CI compiles them.

## 5. Database integration status

- PostgreSQL 17.12. All migrations apply to an empty database.
- **New migration `ai.0003_draft_order_key`**: adds and fills `ai.draft.dedupe_key`, with a partial unique index, so one order can be sent or saved only once. It is applied to the demo and test databases, **not to your development database `fortunex`**. After your approval of this report:

```powershell
cd backend; .venv\Scripts\python manage.py migrate
```

- Every business table has row-level security. Three exceptions are by design: `core.document_mailbox` (RLS on, owner role only), `adm.user` and `adm.user_company_access` (read during sign-in, before a company is known).
- The login in `backend/.env` is a superuser, for which PostgreSQL ignores row-level security. The demo's API therefore uses its own limited role, as production does.

## 6. AI extraction accuracy results

**Fixed readers on real documents: no wrong value is known after the fixes.**

| Measure | Result |
|---|---|
| Orders found | 10 of 10, and no draft from any other file |
| Pieces and amount per order | 10 of 10 equal to the ERP Agent's expected results |
| Largest order | Catalyst 09839: 79,261 pcs, USD 336,859.25 |
| Values compared one by one with the ERP Agent, before the fixes | 1,003; 994 equal |
| The 9 differences, checked against the PDFs | Ours right in all 9: the full style name on the PI, and no PO date where the PO prints none |
| Wrong in both systems | The colour of D1. Now right here, still wrong in the ERP Agent |

The sample is small: 5 different order files (two more are exact copies) from two buyer groups, Falabella and Wal-Mart through Catalyst. The figures say nothing about other buyers or layouts.

**AI model: no result.** There is no measurement until real documents are read with a real key and compared with checked answers (decision A5).

## 7. Security findings

| Finding | Level | Status |
|---|---|---|
| No Role & Data Scope module. Every permission is refused and no role-based approver can be found | **Blocks production** | Safe by default, but nobody can work. Open |
| D4, D5: double order, made-up value | High | Fixed |
| The local demo has a sign-in without a password | Contained | Development server on this PC only. It refuses to start elsewhere, and is in neither the container image nor the web build. Tested. Do not expose the demo's ports to a network |
| The web app's server (Vite) and API of the demo listen on this PC only | — | Checked |
| `check --deploy` W003: no CSRF middleware | None | The API takes bearer tokens, not cookies |
| `check --deploy` W002: no `X-Frame-Options` from Django | Low | The API returns JSON. The web host must send the header; check it at the first deployment |
| Development login is a PostgreSQL superuser | Low | Local only. Use a limited login for anything shared |
| No malware scan in development or in the demo | Low | Production settings refuse to start without one |
| Card and bank numbers are redacted before a model call; document text is never stored in the call log | — | In place |

## 8. Local demo readiness

**Ready.** Guide, people and script: [modules/local-demo.md](modules/local-demo.md).

```powershell
powershell -ExecutionPolicy Bypass -File scripts\local-demo.ps1
```

Checked on this PC, from an empty database:

- Django, React, PostgreSQL and both workers run together, using about 0.6 GB. Opening the app and reviewing an order works in the browser.
- All 43 sample files were uploaded and worked through in 34 seconds.
- A new buyer went through create, submit, refusal of self-approval, approval by another person and re-check, and its order was released.
- A killed AI worker came back by itself. A second start is refused. Stopping leaves no program running.

Watch for:

- **The demo ends before the ERP save** (§9, blocker 1).
- The sample orders' ship dates have passed, so every order shows a warning and a red band.
- The PC had 2.8 GB of memory free with the demo running. Close other programs before a presentation.
- Drive C: had 26 GB free.

## 9. Remaining blockers

| # | Blocker | Blocks | Exact reason |
|---|---|---|---|
| 1 | **No Sale Order module** | Saving any order | No draft target is registered for `BUYER_PO` or `SALES_ORDER_EXCEL`; `submit` answers `no_save_target` |
| 2 | **No Role & Data Scope module** | Any use outside the local demo | At the time of this report `DenyAllChecker` refused every permission and `APPROVER_DIRECTORY` was empty. Permissions, data scope and approvers by role were built on 14 December 2026 (steps 1 to 3 of [that module](modules/role-and-data-scope.md)) |
| 3 | AI model not proven | Documents without a fixed reader | No key, no accuracy figure, decision A2 open |
| 4 | No real Wal-Mart or Cencosud file | Trust in those two readers | Please supply one or two of each |
| 5 | Azure never deployed | Production | Templates compile, but nothing has run there |

## 10. Exact next development priorities

For the management demonstration within 30 days:

1. **Review this report and commit the changes.** CI then checks them.
2. **Role & Data Scope module**: roles, permissions per company, business teams, approver lookup. It replaces the demo's fixed people and unblocks every other module.
3. **Sale Order module** with its draft target (`MER-03`, approval policy `SALE_ORDER`). This completes upload → approval → ERP record, the heart of the demonstration. Its save must set the AI columns and keep the order key unique in the business table as well.
4. **Buyer mappings** (correction memory): buyer aliases first, so that a PI and a PO of one order are linked.
5. **Real Wal-Mart and Cencosud files** through their readers; then the other buyer readers, in order of business volume.

After the demonstration:

6. Gemini with a paid key on a checked set of documents, with an accuracy figure per field.
7. Cost-sheet, factory-invoice and shipment extractors, each with its module.
8. First Azure deployment, with malware scan, OCR and a restore test.
