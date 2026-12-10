# Fortunex ERP — infrastructure

| Path | What |
|---|---|
| `bicep/main.bicep` | one environment: VNet, private PostgreSQL 17, Key Vault, Container Registry, managed identity, Container Apps (API + migrate / audit-seal / approval-deadlines / notify-dispatch / maintenance jobs), Static Web App with linked API backend, Log Analytics + Application Insights |
| `bicep/envs/*.bicepparam` | per-environment parameters; secrets are read from pipeline environment variables |
| `docker/docker-compose.yml` | local PostgreSQL |

## First deployment of an environment

1. Create the Entra app registrations: **Fortunex ERP API** (expose scope `access_as_user`) and
   **Fortunex ERP Web** (SPA, redirect URI = web URL, API permission to that scope).
2. Set `FX_ENTRA_TENANT_ID`, `FX_ENTRA_API_AUDIENCES`, `FX_PG_ADMIN_PASSWORD`, `FX_DB_APP_PASSWORD`
   (≥ 24 chars) and `FX_DJANGO_SECRET_KEY` as environment secrets of the deploying pipeline.
3. The registry is created by the same template, so the very first run uses a placeholder image:
   `-p apiImage=mcr.microsoft.com/k8se/quickstart:latest`. Then build/push `backend/Dockerfile`
   to the registry and deploy again with the real tag.
4. Start the migrate job (`az containerapp job start -n <migrateJobName> -g <rg>`) before every
   new API revision.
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

Before production (W4): Azure Front Door with WAF and custom domain, Key Vault private endpoint,
PostgreSQL Entra-only authentication with managed identity, read replica for reporting.

The Bicep files are compiled and linted by CI (`infra` job); they have not yet been deployed.
