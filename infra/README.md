# Fortunex ERP — infrastructure

| Path | What |
|---|---|
| `bicep/main.bicep` | one environment: VNet, private PostgreSQL 17, Key Vault, Container Registry, managed identity, Container Apps (API + migrate / audit-seal / approval-deadlines / notify-dispatch / documents / ai-runs / mailboxes / maintenance jobs), document storage (private Blob, Defender for Storage malware scanning) and Azure AI Document Intelligence (OCR), Static Web App with linked API backend, Log Analytics + Application Insights |
| `bicep/envs/*.bicepparam` | per-environment parameters; secrets are read from pipeline environment variables |
| `docker/docker-compose.yml` | local PostgreSQL |

## First deployment of an environment

1. Create the Entra app registrations: **Fortunex ERP API** (expose scope `access_as_user`) and
   **Fortunex ERP Web** (SPA, redirect URI = web URL, API permission to that scope).
2. Set `FX_ENTRA_TENANT_ID`, `FX_ENTRA_API_AUDIENCES`, `FX_PG_ADMIN_PASSWORD`, `FX_DB_APP_PASSWORD`
   (≥ 24 chars), `FX_DJANGO_SECRET_KEY` and `FX_FIELD_ENCRYPTION_KEYS` (see `backend/.env.example`; keep a
   copy in a safe place, stored bank account numbers cannot be read without it) as environment secrets
   of the deploying pipeline.
3. The registry is created by the same template, so the very first run uses a placeholder image:
   `-p apiImage=mcr.microsoft.com/k8se/quickstart:latest`. Then build/push `backend/Dockerfile`
   to the registry and deploy again with the real tag.
4. Start the migrate job (`az containerapp job start -n <migrateJobName> -g <rg>`) before every
   new API revision. The migrations create the extensions `pg_trgm` and `btree_gist`;
   the template allow-lists them on the server (`azure.extensions`). On the first deployment, appoint the
   first administrator and the first Management user with `grant_role` (`backend/README.md`).
5. Notification e-mail (optional; notifications stay in-app without it). An Exchange and Entra
   administrator:
   - creates a shared mailbox for ERP notifications (no licence needed);
   - grants the environment's managed identity the Microsoft Graph application permission
     `Mail.Send` (admin consent);
   - limits that permission to the shared mailbox with an Exchange application access policy
     (`New-ApplicationAccessPolicy -AccessRight RestrictAccess -AppId <identity client id>
     -PolicyScopeGroupId <mail-enabled group containing only the mailbox>`), so the identity
     cannot send as anyone else.

   Then set `FX_NOTIFY_MAILBOX` and `FX_WEB_BASE_URL` (the https address of the web app) and deploy:
   the template turns on the Graph sender and adds the `notify-dispatch` job (every minute).
6. Documents. The template creates a private storage account (no shared keys, reachable only from
   the apps subnet and Defender's scanner), the `documents` container, **Defender for Storage
   malware scanning on upload** (capped at 500 GB a month; billed per GB scanned), and an Azure AI
   Document Intelligence account for OCR (Entra-only). The managed identity gets a custom role
   limited to read/write/delete blobs and read their index tags, and *Cognitive Services User*.
   The deploying identity therefore needs *User Access Administrator* (or *Owner*) on the resource
   group, and the subscription must allow Defender for Storage. The `documents` job runs every minute.
7. Mailbox intake (optional). An Exchange and Entra administrator creates or chooses the intake
   mailboxes (e.g. `po@`, `commercial@`), grants the managed identity the Graph application
   permission `Mail.Read` (admin consent), and limits it to those mailboxes with an application
   access policy, exactly as in step 5. Then set `FX_DOCUMENT_MAILBOXES`
   (`po@fortunex.example=FX,commercial@fortunex.example=FX`) and deploy: the template adds the
   `mailboxes` job (every 5 minutes). Sender, subject and body are kept as context only.
8. AI model (optional). The `ai-runs` job always runs: known buyer layouts need no model. To let a model
   read other layouts, first settle decision A2 (paid tier, no-training terms), store the key as the
   Key Vault secret `ai-gemini-api-key`, then set `FX_AI_PROVIDER=gemini` and deploy. Each company's
   kill switch and monthly budget are in the web app (*AI automation*).

Before production (W4): Azure Front Door with WAF and custom domain (allow 250 MB request bodies on
the upload route), Key Vault and Storage private endpoints,
PostgreSQL Entra-only authentication with managed identity, read replica for reporting.

The Bicep files are compiled and linted by CI (`infra` job); they have not yet been deployed.
