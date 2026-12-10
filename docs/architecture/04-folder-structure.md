# 5. Folder Structure (Monorepo)

One repository, independently built apps, shared contracts. Monorepo keeps API contract, web, mobile and infra changes in one reviewed pull request.

```
fortunex-erp/
├── CLAUDE.md
├── README.md
├── .github/
│   ├── workflows/                 # ci-backend.yml, ci-web.yml, ci-mobile.yml, deploy-*.yml
│   ├── CODEOWNERS                 # module ownership → reviewers
│   └── pull_request_template.md
├── docs/
│   ├── architecture/              # this blueprint
│   ├── adr/                       # 0001-modular-monolith.md, 0002-uuidv7.md, ...
│   ├── api/                       # generated OpenAPI snapshots per version
│   ├── modules/                   # functional specs per module (processes, rules, screens)
│   ├── runbooks/                  # deploy, rollback, DR, incident, restore drill
│   └── user-guides/
│
├── backend/                       # Django + DRF
│   ├── pyproject.toml             # deps (uv/poetry), ruff, mypy, import-linter contracts
│   ├── manage.py
│   ├── Dockerfile
│   ├── config/
│   │   ├── settings/              # base.py, local.py, test.py, staging.py, production.py
│   │   ├── urls.py                # mounts /api/v1/<module>/
│   │   ├── asgi.py / wsgi.py
│   │   └── celery.py
│   ├── fortunex/
│   │   ├── shared_kernel/         # framework-light building blocks
│   │   │   ├── domain/            # Entity, AggregateRoot, ValueObject, DomainEvent,
│   │   │   │                      # Money, Quantity, DateRange, Result/errors
│   │   │   ├── application/       # UnitOfWork, Command/Query bus, base UseCase
│   │   │   └── infrastructure/    # BaseModel (uuid7, tenancy, audit cols, soft delete,
│   │   │                          # version), TenantManager, repository base
│   │   │
│   │   ├── platform/              # cross-cutting technical capabilities
│   │   │   ├── tenancy/           # context resolution, RLS session settings, middleware
│   │   │   ├── identity/          # Entra ID JWT auth, permission & data-scope engine
│   │   │   ├── audit/             # audit writer, hash chain, query API
│   │   │   ├── numbering/
│   │   │   ├── workflow/          # state machines, approval matrix, escalations
│   │   │   ├── events/            # outbox, relay, subscriber registry
│   │   │   ├── notifications/     # in-app, email, Teams, push
│   │   │   ├── attachments/       # Blob adapter, AV scan hook, signed URLs
│   │   │   ├── integrations/
│   │   │   │   ├── graph/         # Microsoft Graph client (mail, SharePoint, Teams, calendar)
│   │   │   │   ├── banking/
│   │   │   │   └── fx_rates/
│   │   │   ├── importexport/      # Excel import framework, validation, job tracking
│   │   │   └── observability/     # logging, OpenTelemetry, correlation id
│   │   │
│   │   └── modules/               # business bounded contexts (same shape each)
│   │       ├── core/              # reference data, party, item master
│   │       ├── administration/
│   │       ├── hr/
│   │       ├── product_development/   # inquiry, style, tech pack, samples, development costing
│   │       ├── merchandising/
│   │       │   ├── domain/
│   │       │   │   ├── entities/        # buyer_order.py, style.py, ta_plan.py ...
│   │       │   │   ├── value_objects/   # size_breakdown.py, delivery_window.py
│   │       │   │   ├── events.py
│   │       │   │   ├── rules/           # pure business rules & validators
│   │       │   │   └── repositories.py  # interfaces only
│   │       │   ├── application/
│   │       │   │   ├── commands/        # create_buyer_order.py, amend_order.py ...
│   │       │   │   ├── queries/         # order_book.py, ta_delays.py
│   │       │   │   ├── event_handlers/  # on_inspection_passed.py
│   │       │   │   └── public.py        # the ONLY API other modules may call
│   │       │   ├── infrastructure/
│   │       │   │   ├── models/          # Django ORM models (db_table='mer"."...')
│   │       │   │   ├── repositories/    # ORM implementations
│   │       │   │   ├── migrations/
│   │       │   │   └── tasks.py         # Celery tasks
│   │       │   ├── api/
│   │       │   │   ├── v1/
│   │       │   │   │   ├── serializers/
│   │       │   │   │   ├── views/
│   │       │   │   │   ├── filters.py
│   │       │   │   │   └── urls.py
│   │       │   │   └── permissions.py
│   │       │   ├── apps.py
│   │       │   └── tests/               # unit (domain), integration (repo/api), factories
│   │       ├── sourcing/
│   │       ├── quality/
│   │       ├── commercial/
│   │       ├── finance/
│   │       ├── reporting/
│   │       ├── ai_assistant/
│   │       │   ├── gateway/             # model router, guardrails, cost meter
│   │       │   ├── retrieval/           # chunking, embeddings, permission filter
│   │       │   ├── tools/               # registered ERP tools (read / draft)
│   │       │   └── ... (domain/application/infrastructure/api)
│   │       └── document_automation/
│   │           ├── templates/           # seed templates (versioned in DB at runtime)
│   │           ├── renderers/           # docx, html→pdf, xlsx
│   │           └── ... (domain/application/infrastructure/api)
│   └── tests/
│       ├── architecture/          # import-linter / boundary tests
│       ├── e2e_api/
│       └── performance/           # locust scenarios
│
├── frontend/
│   └── web/                       # React + TypeScript + Material UI (Vite)
│       ├── package.json
│       ├── src/
│       │   ├── app/               # bootstrap, providers, router, MSAL auth, theme
│       │   ├── layout/            # Dynamics-365-style shell: app bar, nav rail,
│       │   │                      # command bar, breadcrumbs, company/branch switcher
│       │   ├── design-system/     # theme tokens, typography, density, icons,
│       │   │                      # wrapped MUI components (FxDataGrid, FxForm, FxLookup)
│       │   ├── shared/
│       │   │   ├── api/           # generated OpenAPI client, query client (TanStack Query)
│       │   │   ├── components/    # list page, record page, approval panel, audit timeline,
│       │   │   │                  # attachments panel, AI side panel
│       │   │   ├── hooks/         # usePermission, useTenant, useDebounce
│       │   │   ├── i18n/          # en, bn
│       │   │   └── utils/
│       │   ├── modules/
│       │   │   ├── administration/
│       │   │   ├── merchandising/
│       │   │   │   ├── routes.tsx
│       │   │   │   ├── pages/      # BuyerOrderList, BuyerOrderForm, TABoard ...
│       │   │   │   ├── components/
│       │   │   │   ├── api/        # module hooks over generated client
│       │   │   │   └── schemas/    # zod validation mirrors API rules
│       │   │   └── ... hr, sourcing, quality, commercial, finance, reporting, ai, documents
│       │   └── test/
│       └── e2e/                   # Playwright
│
├── mobile/                        # React Native (Expo, TypeScript)
│   ├── src/
│   │   ├── app/                   # navigation, MSAL auth
│   │   ├── offline/               # local DB (WatermelonDB/SQLite), sync queue, conflict rules
│   │   ├── features/
│   │   │   ├── inspection/        # offline AQL inspection, photos, signature
│   │   │   ├── approvals/         # approve POs, leave, expenses on the go
│   │   │   ├── attendance/        # geo check-in for factory visits
│   │   │   ├── orders/            # order status lookup
│   │   │   └── assistant/         # AI chat
│   │   └── shared/                # reuses generated API client types
│   └── e2e/                       # Detox / Maestro
│
├── packages/                      # shared JS/TS packages
│   ├── api-client/                # generated from OpenAPI (single source of truth)
│   └── domain-constants/          # status codes, permission keys (generated from backend)
│
├── infra/
│   ├── bicep/ (or terraform/)
│   │   ├── modules/               # network, postgres, redis, container-apps, storage,
│   │   │                          # keyvault, frontdoor, monitoring
│   │   └── envs/                  # dev, test, staging, prod parameter files
│   ├── docker/                    # docker-compose for local dev (postgres, redis, azurite)
│   └── scripts/                   # db restore drill, seed reference data
│
└── tools/
    ├── codegen/                   # OpenAPI → TS client, permissions → TS constants
    └── data-migration/            # legacy Excel/old-system migration pipelines
```

## Conventions

| Area | Convention |
|---|---|
| Module boundary | Only `application/public.py` and published events are importable by other modules (import-linter contract fails CI otherwise) |
| API | `/api/v1/<module>/<resource>/`; plural nouns; cursor pagination; filter/sort via query params; RFC 7807 problem+json errors; `Idempotency-Key` header on POST |
| Branching | Trunk-based, short-lived feature branches, PR review by CODEOWNERS, conventional commits |
| Quality gates | ruff, mypy (strict in domain), pytest ≥ 80% domain coverage, ESLint, tsc, Playwright smoke, OpenAPI diff check (no breaking change in v1) |
| Config | 12-factor; secrets only from Key Vault via managed identity |
| Releases | Semantic version per deploy, migrations run as a pre-deploy job, feature flags for incomplete features |
