# Fortunex ERP — Architecture Blueprint

**Owner:** Chief Architect, Fortunex Ltd
**Business:** Garments Buying House
**Status:** v1.1 (2026-12-09), revised after business discovery
**Design targets:** 1,000+ concurrent users · multi-company · multi-branch · 20+ year lifespan

| # | Document | What it answers |
|---|----------|-----------------|
| 1 | [01-system-architecture.md](01-system-architecture.md) | How the whole platform is built, deployed, secured and scaled |
| 2 | [02-module-hierarchy.md](02-module-hierarchy.md) | Every module, sub-module and business process, and how they depend on each other |
| 3 | [03-database-architecture.md](03-database-architecture.md) | Schemas, conventions, multi-tenancy, audit, partitioning, ERDs |
| 4 | [04-folder-structure.md](04-folder-structure.md) | Monorepo layout for backend, web, mobile, infra |
| 5 | [05-roadmap.md](05-roadmap.md) | 30-day MVP and 6-month ERP roadmap |
| 6 | [06-mvp-database-design.md](06-mvp-database-design.md) | Table-by-table design of the 30-day MVP database (columns, constraints, indexes, RLS, seed data) |
| 7 | [07-phase2-roadmap.md](07-phase2-roadmap.md) | Phase-2 roadmap: what to build next, module by module, following the Fortunex Order Life Cycle (F01–F21, R01–R41) |
| 8 | [08-ai-native-architecture.md](08-ai-native-architecture.md) | **AI as a core platform layer**: document intake → extraction → rules → AI draft → human review → approval → commit; what the existing AI engine gives us; `[AI]` provenance and `ai` schema; autonomy levels; AI automation analysis per lifecycle step |
| 9 | [09-shipping-documents.md](09-shipping-documents.md) | **Buyer PO to packing list and commercial invoice**: what Commercial's browser tool does, the rules the ERP takes over, factory and buyer documents kept apart, tables, checks, readers and the plan to replace the tool |
| M1 | [../modules/approval-engine.md](../modules/approval-engine.md) | Approval Engine developer guide: SOP approvals, Day-N deadlines, escalation, how modules submit documents |
| M2 | [../modules/notification-framework.md](../modules/notification-framework.md) | Notification Framework guide: AI analysis, notification types, in-app inbox, e-mail through Microsoft Graph, how modules notify people |
| M3 | [../modules/document-intake.md](../modules/document-intake.md) | Attachment & Document Intake guide: AI analysis per document type (detection, extraction, validation, ERP mapping, review), upload and mailbox intake, processing queue, malware scan, OCR, classification, security design |
| M4 | [../modules/ai-platform-core.md](../modules/ai-platform-core.md) | AI Platform Core guide: the Hub's engine, classification, extraction, validation, rules, drafts and confidence, human review, how a module saves approved drafts |
| M6 | [../modules/role-and-data-scope.md](../modules/role-and-data-scope.md) | Role & Data Scope design, **step 1 of 5 built**: roles, permissions per company, business teams, what each person sees, separation of duties, delegation, approver lookup |
| M7 | [../modules/company-banks.md](../modules/company-banks.md) | Companies' bank accounts: two-person check, encrypted numbers, Excel import |
| Demo | [../modules/local-demo.md](../modules/local-demo.md) | Local demo on one PC without Azure or Docker: start, demo people, demonstration script, why it cannot reach production |
| Audit | [../AI_PLATFORM_INTEGRATION_REPORT.md](../AI_PLATFORM_INTEGRATION_REPORT.md) | AI Platform integration audit, 13 December 2026 |
| P2.2 | [../modules/master-data.md](../modules/master-data.md) | Master Data guide: AI analysis, buyers / brands / suppliers / factories as roles of one party, approval and duplicate check, profiles, seasons, currencies and rates, how other modules use `masters.public` |
| ADR | [../adr/0001-replace-mozart.md](../adr/0001-replace-mozart.md) | **Fortunex ERP replaces BlueKaktus Mozart**: team-by-team cut-over, Mozart decommissioned in month 6 |
| ADR | [../adr/0002-ai-native-platform.md](../adr/0002-ai-native-platform.md) | **AI is a native platform layer** (accepted): AI drafts, people review and approve; the ERP Automation Hub's readers become a shared `fortunex-docintel` package |
| D | [../discovery/01-business-discovery.md](../discovery/01-business-discovery.md) | **What Fortunex's own documents say**: trading model, 8 entities, order life cycle F01–F21, SOP approval matrix, timed rules, commercial gates, Mozart status, conflicts |

## The decisions that shape everything

| # | Decision | Why |
|---|----------|-----|
| D1 | **Modular monolith** (one Django deployable, strict module boundaries), not microservices on day one | 1,000 users is well within one horizontally scaled app tier. Microservices would multiply cost and failure modes for a small team. Boundaries are enforced so any module can be extracted later. |
| D2 | **Clean Architecture inside each module** (domain → application → infrastructure → API) | Business rules outlive frameworks. In 20 years Django or React may be replaced; the domain layer should survive. |
| D3 | **API-first**: every capability is a versioned REST endpoint (`/api/v1/...`) with OpenAPI contract | Web, mobile, AI assistant, Power BI and partner integrations all use the same contract. |
| D4 | **Shared database, shared schema, tenant columns** (`company_id`, `branch_id`) + PostgreSQL Row-Level Security | Lowest operating cost, simplest cross-company consolidation, defence in depth against data leaks. |
| D5 | **One PostgreSQL schema per module** (`core`, `mer`, `com`, `fin` …) | Ownership is visible in the database, cross-module joins are explicit, extraction is easier. |
| D6 | **UUIDv7 primary keys + human document numbers** from a numbering-series engine | Time-ordered keys index well, are safe to merge across companies and to expose in APIs; business users get readable numbers (`FX-DHK-PO-2026-000123`). |
| D7 | **Audit trail is infrastructure, not a feature**: append-only, partitioned, hash-chained audit log written in the same transaction | Buyers, banks and auditors require proof of who changed what. Cannot be retrofitted. |
| D8 | **Transactional outbox + event bus** for cross-module side effects | Modules stay decoupled; no lost events; enables integrations, notifications and AI indexing. |
| D9 | **Microsoft Entra ID (Azure AD) SSO + RBAC with data scopes** | Company already lives in Microsoft 365; one identity, MFA and conditional access for free. |
| D10 | **AI through a gateway** (Gemini behind an internal AI service with permission-aware retrieval, prompt logging and cost control) | AI must never see data the user can't see, and the model vendor must be replaceable. |

| D11 | **Fortunex ERP replaces Mozart** ([ADR-0001](../adr/0001-replace-mozart.md)), cut over by business team | Mozart is built for Indian manufacturers; the trading model, Commercial gates, DDP logistics and multi-entity USD finance need a purpose-built system |
| D12 | **Contract P&L is the core financial object** (sale price − factory price − materials − internal reserves per Sales Contract) | Fortunex trades and does not earn commission; every report management uses is built on it |
| D13 | **AI-native, human-approved** ([ADR-0002](../adr/0002-ai-native-platform.md)): AI is a platform layer that turns documents into drafts; rules and SOP approvals stay in control; autonomy L0–L3 per document type | Most ERP input arrives as buyer and supplier documents; designing every module for drafts, provenance and review from day one avoids retrofitting AI into every table and screen |

Changes to any decision above require an ADR in `docs/adr/`.
