# Fortunex ERP

ERP for Fortunex Ltd (garments buying house): order spine from Sale Order to Sales Contract,
commercial & logistics, quality, finance, HR, reporting and AI. Replaces BlueKaktus Mozart
([ADR-0001](docs/adr/0001-replace-mozart.md)).

| Folder | Contents |
|---|---|
| [docs/](docs/architecture/README.md) | architecture, database design, roadmap, business discovery, ADRs |
| [backend/](backend/README.md) | Django + DRF API (modular monolith, PostgreSQL with row-level security) |
| [frontend/web/](frontend/web/README.md) | React + Material UI web client (Dynamics 365 style) |
| [infra/](infra/README.md) | Azure Bicep, local Docker |
| `.github/workflows/` | CI: lint, types, module boundaries, tests, OpenAPI, image build, Bicep compile |

Roadmap and current scope: [docs/architecture/05-roadmap.md](docs/architecture/05-roadmap.md). What to build next, step by step through the Order Life Cycle: [docs/architecture/07-phase2-roadmap.md](docs/architecture/07-phase2-roadmap.md).
