# Fortunex ERP — backend (Django + DRF)

Modular monolith following [the architecture](../docs/architecture/README.md). PostgreSQL is the
only supported database (schemas, row-level security, partitioning).

## Layout

| Path | What |
|---|---|
| `config/` | settings per environment (`dev`, `test`, `prod`), URLs, WSGI/ASGI |
| `fortunex/shared_kernel/` | framework-free domain primitives (UUIDv7 ids, errors), request context, base models, RLS SQL helpers, problem+json errors |
| `fortunex/platform/tenancy/` | tenant group → companies → locations (`core` schema), business holidays and calendars, RLS functions and policies |
| `fortunex/platform/identity/` | users and company access (`adm`), Entra ID token validation, request-context middleware, `/api/v1/me` |
| `fortunex/platform/audit/` | append-only, partitioned, hash-chained `audit.audit_log`; automatic model auditing |
| `fortunex/platform/observability/` | correlation ids, JSON logs, health probes |
| `fortunex/platform/approvals/` | SOP approval engine: policies, requests, Day-N deadlines, reminders and escalation ([guide](../docs/modules/approval-engine.md)) |
| `fortunex/platform/notifications/` | notification types, in-app inbox, e-mail preferences, e-mail outbox sent through Microsoft Graph ([guide](../docs/modules/notification-framework.md)) |
| `fortunex/modules/` | business modules (merchandising, sourcing… from week 2) |

## How a request is secured

1. `CorrelationIdMiddleware` assigns `X-Request-ID`.
2. `RequestContextMiddleware` opens a transaction, validates the Entra ID bearer token
   (RS256, tenant, audience, scope), loads the provisioned user, resolves granted companies and
   the active one (`X-Company-Id`), then runs `set_config('app.company_ids', …, true)`.
3. PostgreSQL row-level security filters every query to those companies. No context → no rows.
4. Every create/update/delete of a `BaseModel` writes an audit row in the same transaction.
5. Errors leave as RFC 9457 `application/problem+json` with the correlation id.

## Local setup

Requires Python 3.12+ and PostgreSQL 16+ (Docker: `docker compose -f infra/docker/docker-compose.yml up -d`).

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
copy .env.example .env   # then edit the values
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py bootstrap_group
.venv\Scripts\python manage.py seed_approval_policies
.venv\Scripts\python manage.py provision_user --email you@fortunex.example --name "Your Name" --companies FX,HL,RG,IG,DTL --default FX
.venv\Scripts\python manage.py runserver
```

API docs: http://localhost:8000/api/docs/ (development settings only allow anonymous access to the schema).

## Quality gates (same as CI)

```powershell
.venv\Scripts\ruff check . ; .venv\Scripts\ruff format --check .
.venv\Scripts\mypy fortunex config
.venv\Scripts\lint-imports
.venv\Scripts\python -m pytest            # unit + integration (needs PostgreSQL)
.venv\Scripts\python -m pytest tests/unit # no database needed
```

## Operations commands

| Command | When |
|---|---|
| `bootstrap_db_roles` | every deployment, before and after `migrate` (creates `fx_app`, grants) |
| `migrate` | every deployment (pre-deploy job) |
| `bootstrap_group` | every deployment; idempotent seed of Fortunex entities |
| `provision_user` | grant a person access to companies |
| `seed_approval_policies` | every deployment; creates missing SOP approval policies (`--reset` restores SOP values) |
| `seal_audit_log` | every minute |
| `process_approval_deadlines` | every 15 minutes; approval reminders and escalations (rule R41) |
| `dispatch_notifications` | every minute when e-mail is on; sends due notification e-mails, retries failures |
| `ensure_audit_partitions`, `verify_audit_chain`, `purge_notifications` | daily |

### Notification e-mail settings

Notifications always appear in the app. E-mail is off until `EMAIL_SENDER` is set:

| Variable | Value |
|---|---|
| `EMAIL_SENDER` | `fortunex.platform.notifications.channels.graph.GraphEmailSender` (Azure); `fortunex.platform.notifications.channels.console.ConsoleEmailSender` writes e-mails to the log for local work; empty = in-app only |
| `NOTIFY_MAILBOX` | shared mailbox the e-mails come from, e.g. `erp-notifications@…` (Graph sender only) |
| `WEB_BASE_URL` | web app address used in e-mail links; must be `https://` in production |
| `NOTIFY_DISPATCH_BATCH` | deliveries per run of `dispatch_notifications` (default 200) |

