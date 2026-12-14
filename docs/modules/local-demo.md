# Local demo — Fortunex ERP on one PC

Invented people only: anyone at this PC may choose one. The real ERP with real logins runs separately, see [People and sign-in](people-and-sign-in.md).

Runs the API, the document worker, the AI worker, the web app and PostgreSQL on a Windows 11 PC. It needs no Azure, no Docker and no Microsoft sign-in. Checked on the demo laptop (16 GB RAM, PostgreSQL 17): the programs use about 0.6 GB of memory together.

## Start

Once, on a new PC: PostgreSQL 17, Python 3.12+ and Node 22+ installed; `backend/.venv` and `backend/.env` as in the [backend README](../../backend/README.md#local-setup); `npm ci` in `frontend/web`. The PostgreSQL login in `backend/.env` must be allowed to create databases and roles.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\local-demo.ps1
```

Open http://localhost:5173 and choose a person. Stop with Ctrl+C. `-Reset` first deletes the demo's earlier data and documents; `-PrepareOnly` prepares the database and stops. Program logs are in `backend/var/localdemo/logs`.

## What it is made of

| Part | In the demo | In production |
|---|---|---|
| Sign-in | Choose a demo person. `backend/localdemo` signs a token with a key made on this PC; the API checks it with its normal validator | Microsoft Entra ID |
| Roles and teams | Real ones, given to the demo people (`localdemo/people.py`) | Given by an administrator |
| Approvers | Found by role and team, with stand-ins | The same code |
| Database | `fortunex_demo`, separate from the development database. The API signs in as `fx_demo_app`, which cannot bypass row-level security | `fx_app`, with the same limits |
| Documents | A local folder, no malware scan, no OCR | Azure Blob, Defender, Document Intelligence |
| Workers | Run all the time, started again when they stop | Container Apps jobs, every minute |
| Everything else | The same code | The same code |

| Person | Can |
|---|---|
| Demo Merchandiser | Team Rani: upload, review and correct drafts, create buyers |
| Demo Sweater Merchandiser | the same for Team Amit; sees nothing of Team Rani |
| Demo Business Head | Team Rani's documents and drafts, take documents without a team, approve orders |
| Demo Commercial Head | see and manage the documents of every team, approve new buyers (`COMMERCIAL_HEAD`) |
| Demo Management | see all approvals, AI settings and business rules, verify bank accounts, all five companies |
| Demo Accounts Head | currencies and bank accounts, all five companies |
| Demo IT Administrator | approval policies, calendar, notification log. No documents, drafts or prices |
| Demo Dubai Merchandiser | the Dubai company only, to show that companies are separate |

## A demonstration

1. **Merchandiser**: upload a buyer PO in the Upload Center. After about half a minute its order is in the Document Inbox.
2. Open the order beside the document. Totals, pack and price checks are done, and every value says where it was found.
3. Open the order of *Falabella de Colombia S.A.S.*: it is blocked, because that buyer is left out of the demo data on purpose. Create the buyer and send it for approval.
4. **Commercial Head**: approve the buyer. The merchandiser could not have approved it.
5. **Merchandiser**: *Check again*. The order is no longer blocked.
6. Upload the same file again: it is recognised as a duplicate.
7. **Sweater Merchandiser** (Team Amit) and **Dubai Merchandiser**: see none of this. As **Commercial Head**, open a document and give it to Team Amit: now the sweater merchandiser sees it.
8. **Commercial Head**: user menu, *Stand-ins for approvals*, hand over to the Business Head for some days. As **Business Head**, a new buyer now waits under *Approvals*, marked "For Demo Commercial Head".

**It ends there.** "Send for approval" stays off, because no ERP module saves Sale Orders yet; the screen says so. The ERP Agent's sample orders have ship dates in 2026 that have passed, so each shows a warning and a red band. Use orders with future dates, or turn the rule `ORD-SHIP-PAST` off in *AI automation* as Management.

## Why it cannot reach production

- The container image copies `config` and `fortunex`, not `localdemo`. `config.settings.localdemo` fails to import there, and no other settings module mentions it.
- The package refuses to start when `DEBUG` is off, when `ALLOWED_HOSTS` has a name other than this PC, or on an Azure or Kubernetes host.
- Its endpoints answer this PC only, and only for the demo people.
- The web sign-in is loaded only by the development server in its own mode (`npm run dev:localdemo`); no build contains it.

Tests: `backend/tests/unit/test_localdemo.py`, `backend/tests/integration/test_localdemo_access.py`, `frontend/web/src/app/localdemo/localdemo.test.tsx`.
