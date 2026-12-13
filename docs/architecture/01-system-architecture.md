# 1. Complete ERP Architecture

## 1.1 Business context

Fortunex is a **garments buying house operating as a trader**: it does not run production lines and does **not** work on commission. It **buys finished garments** from 35+ factories (mainly Bangladesh, including the sister factory Simba Fashions) and **sells** them to international buyers (Walmart US/CA/MX, Catalyst, Aeropostale, Falabella, Cencosud, Arvind, Topson Downs and others) through **five selling entities in Hong Kong and the UAE**, all trading in **USD**. The margin is the sale price minus the factory price minus Fortunex's own costs (freight, duty, finance, commercial), so **contract P&L** is the key management number. See [Business Discovery](../discovery/01-business-discovery.md) for the evidence.

Every order is either **FOB** (the factory buys all materials) or **CMPT** (Fortunex books fabric and trims through RMPOs and pays the factory a CMPT rate), and is sold on **FOB, DDP or LDP** terms. On DDP orders Fortunex itself clears US customs and delivers to the buyer's warehouses.

Its core value is:

1. Winning orders (design, sampling, costing, negotiation, Walmart Retail Link)
2. Placing them with the right factories (Sales Contract / GMPO, CMPT material sourcing)
3. Controlling them until shipment (buyer-wise T&A, approvals, quality, daily production follow-up)
4. Shipping and closing them (15 commercial status gates, documents, bank submission, DDP delivery, contract P&L)

The ERP therefore centres on the **Order lifecycle**, not on manufacturing. Everything — HR, Finance, Reporting, AI — supports that spine.

```
Inquiry → Style (AI tech-pack import) → HS code & duty → Sampling loop → Costing rounds
   → Selection & projection → (Walmart Retail Link quote) → Buyer PO → Sale Order (FOB/CMPT)
   → Order costing (2-step) → [CMPT: BOM → RMPO] → CBD → Sales Contract / GMPO to factory
   → Materials, FIT/PP, production follow-up → Testing & final inspection
   → Shipment projection → Container costing → Booking → Stuffing → Sailed
   → Invoice/PL/BL (maker–checker) → Bank submission → ISF/AMS → [DDP: clearance, POD]
   → Cost-bill closure (±3%) → Buyer receipt → Factory payment (back-to-back) → Contract P&L
```

## 1.2 Architecture style

**Modular monolith with Clean Architecture, API-first, event-driven at the edges.**

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                               CLIENT CHANNELS                                │
│  Web (React + MUI)   Mobile (React Native)   Outlook/Teams add-ins   Power BI│
│  Partner portals (buyer / supplier, phase 2)   AI chat (web + Teams bot)     │
└───────────────┬──────────────────────────────────────────────────────────────┘
                │ HTTPS (TLS 1.2+)
┌───────────────▼──────────────────────────────────────────────────────────────┐
│ EDGE: Azure Front Door + WAF  →  CDN (static web)  →  API rate limiting      │
└───────────────┬──────────────────────────────────────────────────────────────┘
                │
┌───────────────▼──────────────────────────────────────────────────────────────┐
│ API TIER  (Django + DRF, stateless containers, N replicas, autoscaled)       │
│                                                                              │
│  Cross-cutting middleware:                                                   │
│  AuthN (Entra ID JWT) → Tenant context (company/branch) → RBAC/data scope →  │
│  Request audit/correlation-id → Validation → Idempotency keys → Throttling   │
│                                                                              │
│  ┌────────────┬──────┬──────────────┬────────────┬──────────┬─────────┐      │
│  │ Admin/Core │  HR  │ Merchandising│ Commercial │ Sourcing │ Quality │      │
│  ├────────────┼──────┴──┬───────────┼────────────┼──────────┴─────────┤      │
│  │  Finance   │Reporting│ AI Asst.  │ Doc Autom. │  Platform services │      │
│  └────────────┴─────────┴───────────┴────────────┴────────────────────┘      │
│   each module: api → application (use cases) → domain → infrastructure       │
└──────┬──────────────────────┬──────────────────────┬─────────────────────────┘
       │                      │                      │
┌──────▼────────┐   ┌─────────▼─────────┐   ┌────────▼─────────────────────────┐
│ PostgreSQL 16 │   │ Redis             │   │ WORKER TIER (Celery)             │
│ Flexible Svr  │   │ cache, sessions,  │   │ outbox relay, notifications,     │
│ HA zone-redund│   │ locks, Celery     │   │ document generation, imports,    │
│ + read replica│   │ broker            │   │ AI indexing, report snapshots,   │
│ + pgvector    │   └───────────────────┘   │ Graph sync, scheduled jobs       │
└──────┬────────┘                           └────────┬─────────────────────────┘
       │ CDC / nightly ELT                           │
┌──────▼────────────────┐  ┌───────────────────┐  ┌──▼──────────────────────────┐
│ Analytics: Fabric /   │  │ Azure Blob Storage│  │ External                    │
│ Synapse lakehouse     │  │ files, tech packs,│  │ • Microsoft Graph (mail,    │
│ → Power BI            │  │ images, generated │  │   calendar, SharePoint,     │
└───────────────────────┘  │ PDFs (immutable)  │  │   Teams)                    │
                           └───────────────────┘  │ • Gemini API (via AI gw)    │
                                                  │ • Bank/SWIFT files, courier │
                                                  │ • Exchange-rate feed        │
                                                  └─────────────────────────────┘
```

### Why a modular monolith

| Concern | Modular monolith | Microservices |
|---|---|---|
| 1,000 users / ~50–150 req/s peak | Easily handled by 3–6 replicas | Overkill |
| Cross-module transactions (PO → T&A → Inspection) | Local ACID transaction | Sagas everywhere |
| Team size (5–12 devs) | One pipeline, one deploy | 10+ pipelines, platform team needed |
| Future extraction | Supported: boundaries enforced by import-linter + per-module schema + events | — |

**Extraction triggers** (documented so the decision is revisited, not forgotten): a module needs an independent release cadence, independent scaling >5× others, or a different data store. First candidates: AI Assistant, Document Automation, Reporting.

## 1.3 Layered design inside each module (Clean Architecture)

```
api/              DRF viewsets, serializers (DTOs), permissions, URL routes
   │  depends on
application/      Use cases / services (CreateBuyerOrder, ApproveLabDip),
   │              commands, queries, transaction boundaries, event publishing
   │  depends on
domain/           Entities, value objects (Money, Quantity, SizeBreakdown),
                  domain rules, state machines, domain events, repository interfaces
   ▲
infrastructure/   Django ORM models, repository implementations, external adapters
                  (Graph, Gemini, Blob), Celery tasks
```

Rules (enforced in CI with `import-linter`):

1. `domain` imports nothing from Django, DRF or other modules.
2. A module may call another module **only** through that module's published `application` interface (`modules.merchandising.application.public`) or by consuming its **events**. Never its ORM models.
3. Cross-module foreign keys are allowed only to **reference data** in `core` (company, branch, currency, UoM, party). Anything else is referenced by ID with no DB-level FK across schemas, except where documented.
4. Every state-changing use case runs in one DB transaction that also writes the **audit record** and **outbox events**.

## 1.4 Multi-company & multi-branch model

```
Tenant (Group: Fortunex Group)
 └── Company (Fortunex Ltd HK, Hopelink HK, R Group HK, Innovative Global UAE,
 │            Dependencia UAE, Arion Inc US, Fortunex USA Corp)  ← legal entity, own books, functional currency USD
      └── Branch / Location (HK office, Dubai office, Dhaka liaison office, US offices)
                                                                 ← operational unit, numbering, approvals
           └── Department / Team (Merchandising Team A – Buyer X)
```

* Every business row carries `company_id`; operational rows also carry `branch_id`.
* The active context comes from the JWT + `X-Company-Id` / `X-Branch-Id` headers, validated against the user's assignments.
* **PostgreSQL Row-Level Security** policies use `current_setting('app.company_ids')` set per transaction, so a missed `WHERE` in code still cannot leak data across companies.
* Group-level users (CEO, group finance) get multi-company scope; consolidation reports run over all allowed companies.
* Inter-company transactions (e.g., HK office invoices BD office) are first-class documents with mirrored entries.

## 1.5 Security architecture

| Layer | Control |
|---|---|
| Identity | Microsoft Entra ID SSO (OIDC, MSAL on web/mobile), MFA + conditional access; service principals for integrations; local accounts only for partner portal users (phase 2) |
| Tokens | Short-lived access JWT (15 min) validated against Entra JWKS; refresh via MSAL; mobile uses PKCE |
| Authorisation | **RBAC** (roles → permissions such as `masters.edit_parties`; approvers come from approval policies) **+ data scopes** (company, branch, buyer, department, own-records). Field-level masking for salary, factory price, internal expenses (freight/duty/finance reserves) and contract margin |
| Segregation of duties | Maker–checker on approvals (cannot approve own PO, cannot pay own voucher); configurable approval matrices by amount/buyer |
| Data | TLS everywhere; Azure-managed encryption at rest; Key Vault for secrets/keys; column encryption for bank accounts and national IDs |
| Network | Private endpoints for PostgreSQL, Redis, Blob, Key Vault; API containers in VNet; WAF (OWASP rules) at Front Door |
| Application | OWASP ASVS L2 baseline, Django security middleware, CSRF for cookie flows, strict CORS, file-type & AV scanning (Defender for Storage) on uploads, idempotency keys on POSTs |
| Audit | Login/logout, permission changes, data changes, exports, AI prompts — all in tamper-evident audit log |
| Compliance | Data retention policies per document class (export docs 10+ yrs), GDPR-style data-subject handling for buyer contacts, Bangladesh Labour Act for liaison-office HR data, HK/UAE/US statutory record keeping per entity, US CBP rules (ISF/AMS) for DDP shipments |

## 1.6 Cross-cutting platform services

| Service | Responsibility |
|---|---|
| **Tenancy** | Resolve company/branch context, enforce RLS settings |
| **Identity & Access** | Users, roles, permissions, data scopes, delegation (acting on behalf while on leave) |
| **Numbering** | Configurable series per company/branch/doc-type/fiscal-year, gap-free where legally required |
| **Workflow & Approvals** | Declarative state machines per document type + approval matrices + escalations + SLA timers |
| **Audit** | Field-level change capture, hash chain, query API |
| **Attachments** | Blob storage, versioning, virus scan, thumbnails, signed URLs |
| **Notifications** | In-app, email (Graph), Teams, mobile push; user preferences; digest mode |
| **Event bus** | Transactional outbox → Celery relay → in-process subscribers; Azure Service Bus when extracted |
| **Integration hub** | Graph API; **Tally Prime** voucher push per entity (if Tally stays the book of accounts); **Simba Fashions** exchange (GMPO/SC out; YY, SMV, wash cost, production status in); Walmart Retail Link / Bamboo Rose data files (export/import, no API); buyer PO formats (Infor Nexus, e-SPS, Walmart pack details, Catalyst MBP); forwarder stuffing reports and booking sheets; courier tracking; exchange rates; Excel import/export framework |
| **Custom fields** | JSONB `ext` column + metadata registry so buyers' special fields don't need migrations |
| **Localisation** | English UI first, Bangla-ready; multi-currency, multi-UoM, time zones (BD, HK, UAE, US, LATAM buyers); buyer-calendar seasons |

## 1.7 AI architecture (Gemini)

> **Superseded by [08 — AI-Native Architecture](08-ai-native-architecture.md) ([ADR-0002](../adr/0002-ai-native-platform.md), accepted 2026-12-10).** AI is now a platform layer that every module is designed against, not an assistant module. The gateway, permission-aware retrieval and "AI proposes, humans dispose" principles below carry over. The section is kept for history.

```
User (web / Teams / mobile)
   │  question + context (current screen, record id)
   ▼
AI Assistant module  ──►  AI Gateway (internal service)
                            ├─ Policy: which tools/data this user may use (same RBAC + scopes)
                            ├─ Retrieval: pgvector over permitted documents (tech packs, emails,
                            │            SOPs, inspection reports) filtered by company/buyer scope
                            ├─ Tools: read-only ERP queries (order status, T&A delays, shipment gates, ISF deadlines),
                            │         draft-only actions (draft email, draft PO) — never auto-commit
                            ├─ Model router: Gemini Pro (reasoning) / Flash (extraction, cheap)
                            ├─ Guardrails: PII redaction, prompt-injection filters, output schema
                            └─ Logging: prompt, tools called, tokens, cost, user, latency → audit
```

**AI use cases by priority**
1. Ask-the-ERP: "Which orders for Buyer X are at risk of missing ex-factory this month?"
2. Document extraction: buyer PO PDFs / Excel (Walmart pack details, Infor Nexus, e-SPS, MBP) → draft Sale Order with pack, channel and delivery breakdown (human confirms). Fortunex already proved this with its own browser tools.
3. Tech-pack summarisation and BOM extraction.
4. T&A delay prediction and early warnings.
5. Email triage: classify buyer/supplier emails from Graph, link them to orders.
6. Inspection report generation and defect trend analysis.
7. Costing assistant: compare to historical costing for similar styles; flag SC factory price vs order costing and CBD reserve gaps.
8. Commercial copilot: build the BL draft, ISF sheet and trucker sheet from SC, invoice and stuffing report; read the forwarder's stuffing report to auto-fill container, seal, vessel, ETD/ETA and BL number; build packing lists and invoices from the PO's packs, the factory's workbook and the booking sheet ([design](09-shipping-documents.md)).
9. Daily production capture: turn factory-QA Teams messages into draft daily production entries (Mozart declared this out of scope).

Principle: **AI proposes, humans dispose.** Every AI-created record is a draft with `source = 'ai'` and the reviewing user is recorded.

## 1.8 Document automation

* Template engine (DOCX/HTML → PDF) for: Sales Contract / GMPO (with Rev no. + date), RMPO, CBD, sample requisition, free-sample challan, sample sale invoice, Commercial Invoice, piece-wise and container-wise Packing Lists, BL draft, Inspection Certificate (IC) to factory, booking request, trucker delivery sheet, buyer-specific cost sheets (LAS, CLS, vendor cost form), Debit/Credit notes, Payslips, Offer letters.
* Templates are versioned per company/buyer; generated documents are **immutable** (hash stored) and linked to the source record and template version.
* Distribution through Microsoft Graph (email from shared mailbox, archive to SharePoint folder per buyer/order, Teams notifications).
* Digital approval stamps/signatures; QR code on documents linking to a verification endpoint.

## 1.9 Reporting & analytics

| Tier | Purpose | Tech |
|---|---|---|
| Operational reports | Lists, registers, status reports, Excel export | API + read replica |
| Dashboards | Role-based KPIs (order book, open SC balance, shipments due by gate, contract margin, receivables vs factory payables) | Materialized views refreshed by Celery |
| Analytics / BI | Trend, buyer profitability, supplier performance, multi-year | CDC → Fabric/Synapse lakehouse → Power BI (star schema) |

Heavy reports **never** run on the primary database.

## 1.10 Deployment architecture (Azure)

| Component | Azure service | Notes |
|---|---|---|
| Web SPA | Azure Static Web Apps or Blob + Front Door CDN | |
| API | Azure Container Apps (→ AKS if scale/complexity demands) | 3+ replicas, autoscale on CPU/RPS, zero-downtime revisions |
| Workers | Container Apps jobs / separate worker app | Autoscale on queue length (KEDA) |
| Database | Azure Database for PostgreSQL Flexible Server, zone-redundant HA | PITR 35 days, geo-redundant backups, 1 read replica |
| Cache/broker | Azure Cache for Redis (Standard/Premium) | |
| Files | Azure Blob (hot → cool → archive lifecycle) | Immutable storage for generated legal docs |
| Secrets | Azure Key Vault + managed identities | No secrets in env files |
| Observability | Application Insights (OpenTelemetry), Log Analytics, Azure Monitor alerts | Correlation ID end-to-end |
| CI/CD | GitHub Actions (or Azure DevOps) → ACR → Container Apps | Bicep/Terraform IaC |
| Environments | dev → test/UAT → staging → production | Separate subscriptions/resource groups for prod |

**Targets:** 99.9% availability; RPO ≤ 5 min; RTO ≤ 1 h; p95 API latency < 400 ms for transactional endpoints; DR region paired (Southeast Asia ↔ East Asia).

## 1.11 Capacity planning (1,000+ users)

* Assume 1,000 named users, ~300 concurrent, ~10 req/min each at peak → ~50 req/s, burst 150 req/s. 4 API replicas (2 vCPU / 4 GB) give ~3× headroom.
* Data growth estimate: ~20k orders/yr × ~40 colour-size lines → ~1M order lines/yr; audit log ~50–100M rows/yr → **monthly partitioning** mandatory from day one.
* 20-year horizon: hot data (current + 2 FY) on primary; older partitions detached to cheaper tablespace / archived to lakehouse, still queryable.

## 1.12 Longevity principles (20+ years)

1. **Domain layer is framework-free** — rewrite UI or swap framework without rewriting rules.
2. **Versioned APIs** — `/api/v1` lives until all clients migrate; deprecations announced in headers.
3. **No vendor lock-in for logic** — Azure services are behind adapters (storage, queue, AI, mail).
4. **Data outlives code** — explicit schemas, documented meaning of every status code, no business data in opaque blobs except `ext` JSONB with registry.
5. **Effective-dated master data** — prices, exchange rates, salary, freight/duty reserves are effective-dated, never overwritten.
6. **ADRs for every significant decision** — future architects know *why*.
7. **Upgrade cadence** — Django LTS → LTS, PostgreSQL major every 2 years, React major within 12 months; dependency bot + monthly patch window.
