# Master Data — developer guide

Sprint 1, package P2.2 ([roadmap](../architecture/07-phase2-roadmap.md)). Database design: [06 §7.4](../architecture/06-mvp-database-design.md#74-schema-core--reference-data-and-masters).

Six masters every order, contract and invoice depends on:

| Master | Stored as | Why this shape |
|---|---|---|
| **Buyer** | `core.party` with role `CUSTOMER` | One company is often several things at once: Lucky Brand is a brand and a customer, Simba is a factory and a related party. One party with roles keeps a single code, address book and approval history; the screens show one role at a time |
| **Brand** | `core.party` with role `BRAND`; `parent_party_id` = the brand owner | Walmart's own brands (No Boundaries, Wonder Nation) are ordered by Catalyst; a Sale Order names customer, end customer and brand separately |
| **Supplier** | `core.party` with role `MATERIAL_SUPPLIER` + `core.supplier_profile` | Fabric, trims and packing suppliers for CMPT orders (RMPO) |
| **Factory** | `core.party` with role `FACTORY` + `core.factory_profile` + `core.factory_certification` | Capabilities, capacity and compliance certificates decide factory allocation |
| **Season** | `core.season` | Buyer calendars (`S1-26`, `C3A-25`, `HO25`, `FYE2028`) are not "year + SS/AW" |
| **Currency** | `core.currency` (global, ISO 4217) + `core.exchange_rate` (per group, dated) | Costing in BDT, INR and CNY; selling in USD |

`core.country` (ISO 3166, global, read-only) is seeded with them; parties and addresses refer to it.

Code lives in `fortunex/modules/masters/` (the business module the folder structure calls `core`; renamed to avoid confusion with the `core` schema and the shared kernel). Other modules use **only** `fortunex.modules.masters.public` — never the models.

## 1. AI automation analysis (ADR-0002)

| Question | Answer |
|---|---|
| What can AI draft? | A **new party** found in a document: a buyer PO from an unknown buyer, a factory invoice from an unknown factory, a supplier PI. AI Platform Core creates the party as a `DRAFT` with `ai_generated`, `ai_confidence` and `ai_draft_id` set (the `[AI]` columns are on `core.party` now), filled from the document's header (name, address, country, tax ids). A **season** code read from a PO (`S1-26`) is proposed to the merchant, not created. |
| What does AI check? | **Duplicates** before anything else: the name key and trigram similarity already used by people (§3) — "Catalyst Brand" vs "Catalyst Creative Group", Walmart ×4. AI proposes a merge; it never merges. |
| What does AI never do? | Approve or activate a party, change a code, merge parties, change a status, enter bank details, or write exchange rates. Codes appear inside Sales Contract numbers for 20 years; they stay human. |
| Human review | Every party, AI-drafted or not, is approved by the Commercial Head through the approval engine (policy `PARTY`, business rule `party_default_active = false`). Reviewing an AI draft sets `ai_reviewed_by` / `ai_reviewed_at`. |
| Autonomy level | L1 (draft only) for parties; L0 for seasons, currencies and rates. |
| Data AI may read | Names, codes, roles, countries and statuses of active parties (for matching). Contacts' personal data is not sent to a model. |

## 2. Lifecycle of a party

```
 DRAFT ──submit──► PENDING_APPROVAL ──approved──► ACTIVE ◄──► ON_HOLD
   ▲                    │  returned / withdrawn        │  ▲
   └────────────────────┘                              ▼  │
                        │ rejected                  BLOCKED
                        ▼                              │
                    REJECTED          ACTIVE/ON_HOLD/BLOCKED ──merge──► MERGED
```

* Created as `DRAFT` (code reserved at once). Edited freely while `DRAFT`.
* **Submit** sends it to the approval engine (`doc_type PARTY`, subject `masters.party`). The engine's handler moves it to `ACTIVE` on approval, back to `DRAFT` when returned or withdrawn, and to `REJECTED` when rejected.
* Only `ACTIVE` parties can be used on new documents (`public.require_active_party`). `ON_HOLD` keeps existing documents running but blocks new ones; `BLOCKED` also tells users to stop work with it.
* **Merge** (duplicates): the party becomes `MERGED` with `merged_into` set. The target must be `ACTIVE`. History stays; the code stays reserved.
* Parties are never deleted. A code is never reused (`UNIQUE (group_id, code)` over all rows).
* After approval the **code cannot change**; the name, addresses, contacts and profiles can (all audited).

## 3. Validation rules

| Rule | Where |
|---|---|
| Code `^[A-Z0-9]{2,8}$`, unique in the group forever | domain + DB CHECK + UNIQUE |
| Code immutable once the party left `DRAFT` | service |
| Name 2–200 characters, not blank, has letters, not an address (a house number first and a street word: "702 SW 8th St, Bentonville"; "7 For All Mankind, LLC" stays a name) | domain + DB CHECK (blank) |
| At least one role; roles from the fixed list (`CUSTOMER`, `BRAND`, `END_CUSTOMER`, `FACTORY`, `MATERIAL_SUPPLIER`, `FORWARDER`, `CARRIER`, `CUSTOMS_BROKER`, `TRUCKER`, `CFS`, `BANK`, `TEST_LAB`, `INSPECTION_AGENCY`, `COURIER`) | domain + DB CHECK + UNIQUE (party, role) |
| **Possible duplicate**: another live party (not merged or rejected) whose name key is equal (case, accents, punctuation and legal suffixes such as Inc., Ltd, S.A. ignored), or whose name is ≥ 0.55 similar (`pg_trgm`), or with the same tax id → refused with the matches (422 `party_possible_duplicate`) unless the user confirms (`confirm_not_duplicate`); the confirmation is written to the audit log (`CONFIRM_NOT_DUPLICATE`) | service |
| Country is an ISO 3166 code in `core.country` | FK |
| Default currency is an active currency | FK + service |
| Tax ids: keys from `BIN`, `TIN`, `VAT`, `EIN`, `TRN`, `GST`, `IEC`; values 3–40 characters of `A-Z 0-9 - /` | domain |
| Business scope `DOMESTIC` only for parties in Bangladesh | domain + DB CHECK |
| A brand needs an owner (parent) with role `CUSTOMER` or `END_CUSTOMER`; no party is its own parent; no cycles. A party that owns brands, or has its own season calendar, keeps its customer role | service + DB CHECK (self) |
| Factory capabilities from the fixed list; monthly capacity 1 – 10,000,000 pieces; certificate validity ends after it starts | domain + DB CHECK |
| Supplier material categories from the fixed list; lead time 0–365 days | domain + DB CHECK |
| Addresses: type from the list, line 1 and city required, one default per type (the first of a type becomes its default) | domain + partial UNIQUE |
| Contacts: name required, e-mail valid, phone `+`, digits, spaces, `-()`; one primary contact; a contact who receives documents needs an e-mail | domain + partial UNIQUE |
| Season code `^[A-Z0-9][A-Z0-9-]{1,19}$`, unique in the group; year 2000–2100; end date after start; buyer must be an active customer | domain + DB CHECK + service |
| Currency ISO 4217 code `^[A-Z]{3}$`, 0–4 minor units; a company's functional currency cannot be switched off | DB CHECK + service |
| Exchange rate > 0, two different active currencies, one rate per pair, date and type | DB CHECK + UNIQUE |
| Optimistic locking on every change (`row_version`) | base model |

## 4. Using masters from another module

```python
from fortunex.modules.masters import public as masters

buyer = masters.require_active_party(order.customer_id, role="CUSTOMER")   # raises if not usable
code = buyer.code                                                           # "WAL", for SC numbers
season = masters.require_season(order.season_id)
usd_per_bdt = masters.rate_on("BDT", "USD", order_date)                      # latest on or before the date
```

`public` returns frozen dataclasses (`PartyRef`, `SeasonRef`), never models, so callers cannot change masters by accident.

## 5. API (`/api/v1/masters`)

| Method and path | What | Permission |
|---|---|---|
| `GET parties?role=&status=&search=&page=` | Parties (search: code, name, tax id) | signed in |
| `POST parties` | Create a `DRAFT` party with its roles (and profile for factories / suppliers) | `masters.edit_parties` |
| `GET parties/similar?name=&tax_id=` | Possible duplicates while typing | signed in |
| `GET / PATCH parties/{id}` | Detail with roles, companies, addresses, contacts, profiles; change (`row_version`) | edit: `masters.edit_parties` |
| `POST parties/{id}/submit` | Send for approval | `masters.edit_parties` |
| `POST parties/{id}/status` | `ACTIVE` ↔ `ON_HOLD` ↔ `BLOCKED` with a reason | `masters.edit_parties` |
| `POST parties/{id}/merge` | Merge into another party | `masters.merge_parties` |
| `PUT parties/{id}/factory-profile`, `PUT …/supplier-profile` | Profiles | `masters.edit_parties` |
| `POST / PATCH / DELETE parties/{id}/addresses[/{aid}]`, `…/contacts[/{cid}]`, `…/certifications[/{cid}]` | Address book and certificates | `masters.edit_parties` |
| `GET / POST seasons`, `GET / PATCH seasons/{id}` | Seasons | edit: `masters.edit_seasons` |
| `GET currencies`, `PATCH currencies/{code}` | Currencies (activate, name, symbol) | edit: `masters.manage_currencies` |
| `GET / POST exchange-rates`, `DELETE exchange-rates/{id}` | Rates | edit: `masters.manage_currencies` |
| `GET countries` | ISO countries | signed in |

Until the Role & Data Scope module ships, the permission checker denies everything, so only reads work outside tests. The approval of a party uses the `PARTY` policy seeded by `seed_approval_policies` (Commercial Head).

## 6. Screens

* **Buyers, Brands, Suppliers, Factories** (`/masters/buyers` …): one list page per role (code, name, country, status; search and status filter) with **New**. The record page (Dynamics-style header + sections) shows general data, roles, address book, contacts and — for factories and suppliers — the profile and certificates, plus **Submit for approval**, **Put on hold / Block / Reactivate** and **Merge**. The create form checks for duplicates as you type.
* **Seasons** (`/masters/seasons`): list with type, year and buyer; create and edit in a dialog.
* **Currencies** (`/masters/currencies`): currencies with active switch; exchange rates per pair and date.

## 7. Security

* `core.party` and its child tables, `core.season` and `core.exchange_rate` have group row-level security; the services filter by group as well. `core.currency` is global (one ISO list for every group): everyone reads it, the application role may only update it (switch on, rename), through the API with `masters.manage_currencies`. `core.country` is read-only for the application role (RLS with a SELECT policy only). Both are seeded by migration.
* Every change is audited (base model), including the duplicate confirmation and status reasons.
* Bank accounts are **not** in this package: they need field encryption with Key Vault keys and are built with the Sales Contract (P2.5).

## 8. Later

Payment and price terms, business teams, colours, sizes, UoM and HS codes (rest of P2.2); party bank accounts (P2.5); AI party drafts (module 4).

## 9. Opening data

`manage.py import_opening_masters FILE.xlsx --email WHO --reason "Where it comes from" [--apply]` fills an empty ERP from one workbook. Without `--apply` it only shows what it would do. One wrong row stops the whole file.

| Sheet | Columns (*required*) |
|---|---|
| Parties | *Code*, *Name*, *Roles* (comma), *Country* (ISO), *Status* (`ACTIVE` / `DRAFT`), Scope, Currency, Owner (code, for brands), Companies (codes), Related, Note |
| Addresses | *Party*, *Type*, *Line 1*, *City*, *Country*, Label, Line 2, State, Postal code |
| Contacts | *Party*, *Name*, Email, Phone, Primary |
| Seasons | *Code*, *Name*, *Type*, *Year*, Buyer |
| Teams | *Team*, *Buyer*, Note |

* All rules of §3 count. A row the ERP already has is skipped and never changed, so a second run is harmless.
* **`ACTIVE` skips the approval of §2.** It is for parties already approved in the system they come from. `approved_by` stays empty, and the audit trail has `OPENING_DATA` with the reason. Anything doubtful goes in as `DRAFT` and takes the normal way to the Commercial Head.
* The command needs the database login; there is no screen or API for it.
* Parties that look alike are listed as `CHECK`. The operator decides, and merges them on screen if needed.
