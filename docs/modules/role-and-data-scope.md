# Role & Data Scope — design

**Status:** Approved by the ERP lead on 13 December 2026 with the recommendations of [§15](#15-decisions-needed). **Steps 1 to 3 of [§14](#14-delivery) are built; steps 4 and 5 are not.** Roles, teams and data scope decide every call, and approvers are found by role and team. What is missing: roles are given with a command, not on a screen (step 4).
**Package:** `fortunex/platform/access/` · **Schemas:** `adm`, `core` · **Sprint 1 module 6**, tickets 1, 2 and the access part of 11

This module decides **who may do what, in which company, on whose records**. It replaces two stand-ins: the permission checker that refuses everything (`DenyAllChecker`, replaced in step 2) and the empty `APPROVER_DIRECTORY` (step 3).

## 1. Five questions, five answers

| Question | Answered by | Example |
|---|---|---|
| Is this person known? | Entra ID and `adm.user` (exists) | |
| Which companies may they enter? | `adm.user_company_access` + row-level security (exists) | FX and IG |
| What may they do there? | `adm.user_role` → `adm.role` → `adm.permission` | Merchant may correct a buyer PO draft |
| On whose records? | the role's data scope, business team membership, `adm.data_scope` | only Team Rani's orders |
| Who approves? | the same roles, through `ApproverDirectory` | Team Rani's Business Head |

Rules that hold everywhere:

1. **Refused unless granted.** No role, no team or no scope means nothing is visible. An error in this module never opens access.
2. **Company first.** A permission counts only in the company where it was granted, and only while the person has access to that company.
3. **A permission and its scope belong together.** Someone who sees all companies' contracts as Commercial and edits orders as Merchant does not thereby edit every team's orders.
4. **Permissions are not approvals.** No `approve` permission exists. The approval policy names the role, and the engine keeps maker ≠ checker.
5. **Nothing is deleted.** Grants, memberships and delegations are ended, with who, when and why. An auditor can ask who could do what on any past day.

## 2. AI automation analysis (ADR-0002)

| Question | Answer |
|---|---|
| Triggers | None. No document starts a change of access |
| Fields AI fills | None. Level **L0**: access is never drafted by AI |
| Rules | AI uses the access of the person asking. A background reading works for the document's company only; its drafts get the document's team (§6.3) and stay invisible to other teams |
| Human control | Every grant, membership, scope and delegation is made by a person. Service accounts cannot hold a role that approves or grants |
| Data AI may read | No table of this module is sent to a model |

## 3. Changes to earlier design, and why

| Earlier design | Now | Why |
|---|---|---|
| Permission `mer.order.approve` (01 §security) | `<module>.<action>`, one dot, no `approve` | The code accepts one dot only; approvers come from policies |
| `ai.review.<doc_type>` (07, 08) | `ai.view_drafts`, plus `ai.review_<doc_type>` such as `ai.review_buyer_po`. The current `ai.review_drafts` is retired | One-dot rule. Merchants review buyer POs; Commercial reviews factory invoices |
| `adm.data_scope` holds `ALL`, `BUSINESS_TEAM`, `CUSTOMER`, `OWN_RECORDS` per user (06 §7.5) | The **role** carries the default scope; team membership gives the team; `adm.data_scope` holds only extra teams or customers | One entry instead of three for a new merchant, and no way for the three to disagree |
| `core.business_team.head_user_id` (06 §7.3) | Dropped. The head is the member with `team_role = HEAD` | Reema and Ravi lead one team together (decided 18 November); one column cannot say that |
| `core.party_company.default_business_team_id` (06 §7.4) | `core.business_team_customer` | Walmart USA is served by Vandana, Amit and Rani; one default team per buyer is wrong |
| Branch scope (01) | Not in this version | The Dhaka office serves all teams; no rule depends on a branch. A `LOCATION` scope can be added without changing the model |

## 4. Database

Column sets `[B]`, `[G]`, `[A]` as in [06 §7.2](../architecture/06-mvp-database-design.md). All tables are audited by the shared kernel. Dates are inclusive and follow `valid_from`, `valid_to NULL`.

```mermaid
erDiagram
    USER ||--o{ USER_COMPANY_ACCESS : enters
    USER ||--o{ USER_ROLE : holds
    ROLE ||--o{ USER_ROLE : "granted as"
    ROLE ||--o{ ROLE_PERMISSION : includes
    PERMISSION ||--o{ ROLE_PERMISSION : "in"
    ROLE ||--o{ ROLE_CONFLICT : "conflicts with"
    USER ||--o{ BUSINESS_TEAM_MEMBER : "is"
    BUSINESS_TEAM ||--o{ BUSINESS_TEAM_MEMBER : has
    BUSINESS_TEAM ||--o{ BUSINESS_TEAM_CUSTOMER : serves
    PARTY ||--o{ BUSINESS_TEAM_CUSTOMER : "served by"
    USER ||--o{ DATA_SCOPE : "also sees"
    USER ||--o{ DELEGATION : "stands in"
```

### adm.permission — the catalogue
[B], global, not per group · `code varchar(80)` UNIQUE, CHECK `^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$` · `module varchar(40)` · `label varchar(120)` · `description varchar(300)` · `kind` CHECK in (`VIEW`,`WORK`,`ADMIN`) · `level` CHECK in (`COMPANY`,`GROUP`) · `is_sensitive bool` · `is_active bool`

*Written only by `sync_permissions` from the code (§5). The API role has SELECT only. `GROUP` permissions change data shared by all companies, so they count only when the role was granted for all companies.*

### adm.role
[B][G][A] · `code varchar(30)`, CHECK `^[A-Z][A-Z0-9_]{1,29}$`, UNIQUE (group_id, code) · `name varchar(80)` · `description varchar(300)` · `is_system bool` · `default_scope` CHECK in (`ALL`,`BUSINESS_TEAM`,`OWN_RECORDS`,`NONE`) · `needs_approval bool` · `is_active bool`

*Codes are those used in approval policies. A system role cannot be renamed by code or deleted. Roles with `needs_approval` follow §8.2.*

### adm.role_permission
[B][G] · `role_id FK` · `permission_id FK` · UNIQUE (role_id, permission_id)

### adm.role_conflict — separation of duties
[B][G] · `role_a_id FK` · `role_b_id FK` · `severity` CHECK in (`BLOCK`,`WARN`) · `reason varchar(300)` · CHECK `role_a_id < role_b_id` (a pair is stored once) · UNIQUE (role_a_id, role_b_id)

### adm.user_role
[B][G]

| Column | Type | Rule |
|---|---|---|
| user_id, role_id | uuid FK PROTECT | |
| company_id | uuid FK NULL | NULL = every company the person may enter, now and later |
| scope_type | varchar(15) NULL | NULL = the role's default; otherwise the values of `default_scope`. Widens or narrows this one grant |
| valid_from, valid_to | date | CHECK `valid_to >= valid_from` |
| status | varchar(16) | CHECK in (`PENDING_APPROVAL`,`ACTIVE`,`REJECTED`,`REVOKED`) |
| approval_request_id | uuid NULL | set while and after approval |
| reason | varchar(300) | CHECK not blank |
| revoked_at, revoked_by, revoke_reason | | CHECK all three set exactly when `REVOKED` |

* EXCLUDE (gist): the same user, role and `COALESCE(company_id, nil)` with overlapping dates, WHERE status in (`PENDING_APPROVAL`,`ACTIVE`).
* INDEX (user_id) WHERE status = 'ACTIVE' — every request · INDEX (role_id, company_id) WHERE status = 'ACTIVE' — finding approvers.
* Revoking takes effect at once; `valid_to` is for planned ends.

### adm.data_scope — access beyond the role
[B][G] · `user_id FK` · `company_id FK NULL` · `scope_type` CHECK in (`BUSINESS_TEAM`,`CUSTOMER`) · `business_team_id FK NULL` · `party_id uuid NULL` · `access` CHECK in (`VIEW`,`WORK`) default `VIEW` · `valid_from`, `valid_to` · `reason` · `revoked_at`, `revoked_by`, `revoke_reason`

* CHECK: team set only for `BUSINESS_TEAM`, party only for `CUSTOMER`, exactly one of them.
* EXCLUDE on user, company, team or party with overlapping dates, WHERE `revoked_at IS NULL`.
* `VIEW` rows extend permissions of kind `VIEW` only: helping out with another team's figures does not allow changing its orders.

### adm.delegation — standing in for an approver
[B][G] · `delegator_id FK` · `delegate_id FK` · `company_id FK NULL` · `role_id FK NULL` (NULL = all approver roles of the delegator) · `starts_on`, `ends_on date NOT NULL` · `reason` · `revoked_at`, `revoked_by`, `revoke_reason`

* CHECK `delegator_id <> delegate_id` · CHECK `ends_on >= starts_on AND ends_on - starts_on <= 60`.
* EXCLUDE on delegator, role and company with overlapping dates, WHERE `revoked_at IS NULL`: one stand-in at a time.
* INDEX (delegator_id, ends_on) WHERE `revoked_at IS NULL`.

### core.business_team
[B][G][A] · `code` UNIQUE (group_id, code), CHECK format · `name` · `product_focus varchar(100)` · `is_active bool`. A team with open records cannot be deactivated.

### core.business_team_member
[B][G] · `business_team_id FK` · `user_id FK` · `team_role` CHECK in (`HEAD`,`MANAGER`,`MERCHANT`,`PD`,`PRODUCTION`,`DATA_ENTRY`,`TECHNICAL`) · `valid_from`, `valid_to` · CHECK range · EXCLUDE (team, user, overlapping dates) · INDEX (user_id), (business_team_id)

*`team_role` describes the person's place in the team (merchant pickers, team page). It grants nothing: rights come from `adm.user_role`. A person may belong to several teams.*

### core.business_team_customer
[B][G] · `business_team_id FK` · `party_id FK core.party` · `company_id FK NULL` · `note` · UNIQUE (business_team_id, party_id, COALESCE(company_id, nil)) · INDEX (party_id)

*Built in the masters module, which knows parties and may depend on this one; the platform may not depend on a business module. For the same reason the foreign key behind `adm.data_scope.party_id` is added by a masters migration.*

### New columns on existing tables

| Table | Column | Use |
|---|---|---|
| `core.document`, `ai.draft` | `business_team_id FK NULL`, INDEX (company_id, business_team_id, created_at DESC) | team scope of documents and drafts |
| `core.document`, `ai.draft` | `customer_party_id uuid NULL` | customer scope, set when the buyer is matched |
| `core.approval_step_approver` | `source` gains `DELEGATION`; `on_behalf_of_id FK adm.user NULL`, CHECK set exactly for `DELEGATION` | stand-ins, shown as "X for Y" |
| `core.approval_step_approver` | `removed_at timestamptz NULL` | no longer an approver; the row stays as history |
| `core.approval_action` | `on_behalf_of_id FK adm.user NULL` | the timeline keeps it for ever |

### Security in the database

* **RLS:** group policy on every table above except the global `adm.permission`. `user_role`, `data_scope`, `delegation` and `business_team_member` get policies for SELECT, INSERT and UPDATE but **none for DELETE**, the pattern already used for `ai.invocation`.
* **Safety-net trigger** (03 §3.4) on `adm.user_role`, `adm.role_permission`, `adm.data_scope` and `adm.user_company_access`: a change made by hand in SQL, without an application context, is written to `audit.audit_log` as `DIRECT_SQL_CHANGE`.
* Company isolation stays in RLS. Team and customer scope stay in the application layer, as decided in [03](../architecture/03-database-architecture.md) and [06 §7.14](../architecture/06-mvp-database-design.md).
* **Extension:** the overlap rules need `btree_gist`. Azure allows only listed extensions and `infra/bicep/modules/postgres.bicep` lists `PG_TRGM` only, so `BTREE_GIST` must be deployed before this migration runs.

## 5. Permission catalogue

Each module declares its permissions in its own `permissions.py`:

```python
EDIT_PARTIES = Permission("masters.edit_parties", "Create and change buyers, factories and suppliers",
                          kind=WORK, level=COMPANY, default_roles=(MERCHANT, COMMERCIAL_EXEC, ...))
```

`manage.py sync_permissions` runs after `migrate` in every deployment. It adds new codes, updates labels and marks vanished codes inactive. `default_roles` are applied **once**, when the code first appears, so a release never overwrites what administrators changed later. A test fails if code checks an undeclared permission or declares one that nothing checks: the role screen never offers a switch that does nothing.

### 5.1 Codes in the first release

"All" in the last column means every role except `VIEWER`.

| Code | Kind | Level | Given at first to |
|---|---|---|---|
| `masters.edit_parties` | WORK | COMPANY | BUSINESS_HEAD, MERCH_MANAGER, MERCHANT, COMMERCIAL_HEAD, COMMERCIAL_EXEC |
| `masters.merge_parties` | ADMIN | GROUP | COMMERCIAL_HEAD |
| `masters.edit_seasons` | WORK | GROUP | BUSINESS_HEAD, MERCH_MANAGER |
| `masters.manage_currencies` | ADMIN | GROUP | ACCOUNTS_HEAD |
| `masters.manage_company_banks` | ADMIN | COMPANY | ACCOUNTS_HEAD, COMMERCIAL_HEAD |
| `masters.verify_company_banks` | ADMIN | COMPANY | ACCOUNTS_HEAD, MANAGEMENT |
| `masters.view_bank_numbers` | VIEW | COMPANY | ACCOUNTS_HEAD, COMMERCIAL_HEAD, MANAGEMENT |
| `documents.view` | VIEW | COMPANY | All, and VIEWER |
| `documents.upload` | WORK | COMPANY | All. Roles that see every team change only their own uploads (§6.4) |
| `documents.manage` | ADMIN | COMPANY | BUSINESS_HEAD, COMMERCIAL_HEAD |
| `ai.view_drafts` | VIEW | COMPANY | MANAGEMENT, BUSINESS_HEAD, MERCH_MANAGER, MERCHANT, DATA_ENTRY, COMMERCIAL_HEAD, COMMERCIAL_EXEC, INTERNAL_AUDIT |
| `ai.run_extraction` | WORK | COMPANY | BUSINESS_HEAD, MERCH_MANAGER, MERCHANT, DATA_ENTRY, COMMERCIAL_HEAD, COMMERCIAL_EXEC |
| `ai.review_buyer_po`, `ai.review_sales_order_excel` *(replace `ai.review_drafts`)* | WORK | COMPANY | BUSINESS_HEAD, MERCH_MANAGER, MERCHANT, DATA_ENTRY |
| `ai.manage_automation` | ADMIN | COMPANY | MANAGEMENT |
| `rules.manage_settings` | ADMIN | COMPANY | MANAGEMENT |
| `approvals.view_all` | VIEW | COMPANY | MANAGEMENT, INTERNAL_AUDIT |
| `approvals.manage_policies` | ADMIN | GROUP | SYSTEM_ADMIN |
| `notifications.view_deliveries` | ADMIN | GROUP | SYSTEM_ADMIN |
| `tenancy.manage_calendar` | ADMIN | GROUP | SYSTEM_ADMIN, HR |
| `access.view` *(new)* | VIEW | GROUP | SYSTEM_ADMIN, MANAGEMENT, INTERNAL_AUDIT |
| `access.manage_users` *(new)* | ADMIN | GROUP | SYSTEM_ADMIN |
| `access.grant_roles` *(new)* | ADMIN | GROUP | SYSTEM_ADMIN |
| `access.manage_roles` *(new)* | ADMIN | GROUP | SYSTEM_ADMIN |
| `access.manage_teams` *(new)* | ADMIN | GROUP | SYSTEM_ADMIN |
| `access.manage_delegations` *(new)* | ADMIN | GROUP | SYSTEM_ADMIN, HR |

Everyone signed in keeps, without a permission: their own approvals, notifications and uploads, delegating their own approvals, and reading master data names and codes.

The other document types get their `ai.review_…` code with their reader. Sale Order, costing, contract and finance permissions arrive with those modules.

### 5.2 Sensitive figures

Factory price, internal expenses (freight, duty and finance reserves), contract margin and salary are permissions too, for example `merchandising.view_factory_price`. This module builds the mechanism; each later module declares its own codes.

* A serializer marks such fields. Without the permission the field is **left out** and its name is listed in `masked`, so a screen shows "Hidden" rather than a misleading 0.
* The same test guards sorting, filtering, Excel export, audit history and AI answers. Otherwise sorting by margin would reveal it.
* A cost sheet *file* shows the same prices, so document types can require a sensitive permission to open.

## 6. Data scope

### 6.1 What a person sees

For permission **P** in company **C**:

1. Take the person's active roles in C (or for all companies) that contain P.
2. Join their scopes (`scope_type`, or else the role's default):
   `ALL` → every record of C · `BUSINESS_TEAM` → records of the teams they are a member of today · `OWN_RECORDS` → records they created or are named responsible for · `NONE` → nothing.
3. Add their `adm.data_scope` rows for C: all rows if P is of kind `VIEW`, otherwise only `WORK` rows.
4. No role with P means nothing, whatever the rows in step 3 say.

| Person | Set-up | Result |
|---|---|---|
| Merchant, Team Rani | MERCHANT + membership Rani | Works on Rani's records |
| The same, covering Amit's sweaters in March | + `data_scope` Team Amit, `WORK`, until 31 March | Both teams, then back to one by itself |
| Commercial executive | COMMERCIAL_EXEC | All teams of their companies |
| Walmart Retail Link member | RL_TEAM (`NONE`) + customer Walmart USA | Walmart records of every team |
| Trainee | MERCHANT with `scope_type = OWN_RECORDS` | Only their own records |

### 6.2 Enforcement

One function, used by every list, record, search, export and AI query:

```python
rows = scoped(Draft.objects.all(), permission="ai.view_drafts")
```

Each scoped model declares which columns hold its company, team, customer and owner. Consequences:

* A record outside the scope answers **404**, not 403: its existence is not confirmed either.
* Changing a record checks the permission in **the record's own company**, not the one selected on screen.
* Moving a record to another team needs `WORK` scope in both teams, and is audited.
* **An approver may always open the document they are asked to decide on**, with its attachments, read only, even outside their scope.
* A document attached to a record (`subject_type`, `subject_id`) follows that record's visibility.

Tests keep it that way: one fails when a model has a `business_team_id` but no scope declaration, another when a list endpoint of a scoped model returns a record of another team.

### 6.3 Which team owns an incoming document

1. The team the uploader selects. It is pre-filled when they belong to one team.
2. Otherwise, once the buyer is known: the only team serving that buyer in `core.business_team_customer`.
3. Otherwise none. With three teams on Walmart USA the system does not guess. Unassigned documents show under **"No team yet"** to people with scope `ALL` and to the uploader. A Business Head can claim one for their team if the buyer is one of their customers.

Documents and drafts that existed before step 2 start unassigned and follow the same route: *Check again* on a draft finds its buyer and team.

### 6.4 How it was built (step 2)

* **Buyer match must be exact.** Only a buyer matched with 100 gives a document its team. A similar name could hand an order to the wrong team. Merged parties count as one.
* **The document's team wins** over the buyer's. Drafts move with their document. A draft waiting for approval blocks the move, because its approvers were chosen for the old team.
* **Seeing everything is not changing everything.** `documents.upload` lets a team correct its documents together. Roles with scope `ALL` (Accounts, Internal Audit, Management, Commercial Executive) rename, replace and archive only what they uploaded themselves; other people's documents need `documents.manage`.
* **Taking a document without a team:** a person with `documents.manage` for a team may take it when the buyer is that team's.
* **Duplicates.** The same file already received from another team is refused as *already received*, without its name, uploader or link. Two drafts for the same PO number of the same buyer do name each other, on purpose: sending an order twice is the greater harm.
* **Approvers** open the draft and its document, read only, for as long as they are named on a step, also after the decision.
* **Open to everyone signed in:** AI status, AI settings and policies, the list of business rules, team names, master data and masked bank accounts of the companies they may enter. These hold no orders or prices.
* **Who gets through each endpoint** is in [`endpoint_access.json`](../../backend/tests/integration/endpoint_access.json): every endpoint, called by every role and by a person without one, on a record of the own team and of another team. A new endpoint, or a change of who gets through, fails the tests until that file is written again and reviewed.

**For developers.** A model with a team declares `scope_columns`; lists start from `scoped(rows, PERMISSION)`, single records use `in_scope(record, PERMISSION)`. A test fails when a model has a `business_team` without the declaration.

## 7. Roles

The 18 roles of [06 §7.5](../architecture/06-mvp-database-design.md), with job titles from the Fortunex user list:

| Role | Job titles today | Default scope | Approves (seeded policies) | Grant needs approval |
|---|---|---|---|---|
| MANAGEMENT | Managing Director, Director | ALL | Costing 2, factory allocation, contract, revisions, container costing 2, payment 2; all escalations | Yes |
| BUSINESS_HEAD | Business Head, VP Merchandising | BUSINESS_TEAM | Sale Order, costing 1, BOM 2, RMPO | Yes |
| MERCH_MANAGER | Merchandising Manager | BUSINESS_TEAM | as Business Head | Yes |
| MERCHANT | Merchandiser, Senior Merchandiser | BUSINESS_TEAM | — | |
| DATA_ENTRY | Data Entry | BUSINESS_TEAM | — | |
| PD_MANAGER | Manager / Sr. Manager Product Development | BUSINESS_TEAM | — | |
| PRODUCTION_MANAGER | Manager / Sr. Manager Production | BUSINESS_TEAM | — | |
| TECHNICAL | Technical team | BUSINESS_TEAM | — | |
| QA | Quality, in factories | BUSINESS_TEAM | — | |
| RL_TEAM | Retail Link team | NONE + customer rows | — | |
| INTERNAL_AUDIT | Internal Audit | ALL | BOM 1 | Yes |
| COMMERCIAL_HEAD | Head Logistics and Commercial | ALL | Party, container costing 1 | Yes |
| COMMERCIAL_EXEC | Executive Logistics and Commercial | ALL | — | |
| ACCOUNTS_HEAD | Head Account and Finance | ALL | Payment 1 | Yes |
| ACCOUNTS_EXEC | Accounts Executive | ALL | — | |
| HR | HR, Admin | NONE | — | |
| SYSTEM_ADMIN | System Administrator | NONE | — | Yes |
| FULL_ACCESS | The ERP owner | ALL | — | Yes |
| VIEWER | — | NONE | — | |

People serving several teams, such as QA and Technical, are members of each. Further roles can be created by copying one; approval policies accept any active role.

`SYSTEM_ADMIN` sets up access but sees no orders, prices or drafts. The current role sheet says "full access"; the difference is decision 1 in §15.

`FULL_ACCESS` is for the one person who owns the ERP, added on 14 December 2026 at their request. It holds every permission on every team's records, and those of later modules by itself. It is no approver: purchase orders, buyers and payments still go to the people named in the approval policies, and nobody approves their own work. Given with `grant_role … --break-glass`, every administrator and Management user is told.

## 8. Control over access itself

### 8.1 Separation of duties

| Pair | Severity | Reason |
|---|---|---|
| INTERNAL_AUDIT + BUSINESS_HEAD, MERCH_MANAGER, MERCHANT or DATA_ENTRY | BLOCK | Would enter or second-approve a BOM they audit |
| ACCOUNTS_HEAD + MANAGEMENT | BLOCK | Would check and release the same payment |
| COMMERCIAL_HEAD + MANAGEMENT | WARN | Would approve container costing twice |
| SYSTEM_ADMIN or FULL_ACCESS + any role that approves | BLOCK | Could grant access and use it |
| COMMERCIAL_EXEC + ACCOUNTS_EXEC | WARN | Would issue and book the same invoice |

A pair counts when both roles overlap in company and dates. `BLOCK` refuses the grant. `WARN` needs a written reason and appears in the access review. Checks run with the user's row locked, so two administrators cannot create a conflict at the same moment. The approval engine still enforces maker ≠ checker and different approvers per step.

### 8.2 Granting

* **Nobody changes their own access**: no role, scope, team or company for oneself.
* Roles marked "needs approval" start as `PENDING_APPROVAL` and go through the approval engine: policy `USER_ROLE`, role MANAGEMENT, scope GROUP, maker ≠ checker. They give nothing until approved.
* Adding an `ADMIN` or sensitive permission to a role follows the same route: changing a role must not be the way round the approval.
* A service account cannot hold a role with `needs_approval`.
* **The last administrator is protected.** At least one active person must hold `SYSTEM_ADMIN` without an end date; ending the last one, by any route, is refused.
* Disabling a user ends nothing in history. It blocks sign-in at the next request and tells the administrator which approvals are waiting for that person.

### 8.3 First administrator

`manage.py grant_role --email … --role SYSTEM_ADMIN --reason …` runs as the database owner, outside the API. It works only while the group has no administrator. The same command appoints the first MANAGEMENT user, because someone must approve the next grants. Later it needs `--break-glass`, which also notifies every administrator and Management. Every use is audited.

### 8.4 Review

The **Access review** page lists who holds what, warnings, ended memberships with a live role, users not seen for 90 days and grants ending within 30. It exports to Excel. Internal Audit has the page through `access.view`.

## 9. Approvals

`AccessApproverDirectory` implements the existing port; its signature does not change.

| Scope | Who is found |
|---|---|
| BUSINESS_TEAM | Active holders of the role in the company **and** members today of `attributes["business_team_id"]`. No team in the request: nobody |
| COMPANY | Active holders in the company |
| GROUP | Active holders in any company |

The engine then removes inactive users, people without access to the company, and the requester, as it does now.

**Delegation** covers approvals only, not permissions or wider data. A person delegates their own; an administrator or HR can do it for someone who is ill. Both people are notified. Either may decide, and the first decision counts. A delegate cannot pass it on, must have access to the company, and is refused where §8.1 blocks the combination. If the delegate is the submitter, maker ≠ checker removes them and the step escalates as usual.

**Reading the code for this design showed that the approval engine fixes the approvers when a step starts.** Once roles can change, that is not enough:

* Someone whose role was revoked yesterday could still approve today.
* A new Business Head or a delegation starting today would not reach steps already waiting.

So the engine gets two changes: it **checks again at the decision** that the person still qualifies, and it **refreshes waiting steps** after an access change and in the existing 15-minute deadline job. If nobody qualifies any more, the step escalates at once instead of waiting unseen.

### How it was built (step 3)

* **Who may decide is worked out in one place**, `approvals/deciders.py`. Starting a step, refreshing it, escalating it and deciding it all ask the same function, so the list on screen and the check at the decision follow the same rules. The stored rows are for the inbox and history; they give no right by themselves.
* **Own right before standing in.** Someone who is an approver and also a stand-in decides in their own right. A stand-in counts only for an approver who could decide this document, so the stand-in of the person who sent it gains nothing.
* **One person, one approval.** Where a request needs different people, a stand-in counts as the person they stand in for too: nobody approves two steps by way of a colleague.
* **A delegation without a role covers all the approver's approvals**, including steps that name them in person. "All approvals" and one role on the same day overlap, and so do "all companies" and one company.
* **Refreshing.** A change of role or a delegation refreshes at once the waiting steps in the companies that the person making the change may enter. The 15-minute job refreshes every company, and catches what changes by date: a delegation that starts or ends, a role or a team membership that runs out.
* **Nobody left:** the step goes to Management at once. If there is no Management user either, the administrators are told once, and the next Management user finds the step waiting.
* **Submitting stays strict.** A document for which a step has no approver is refused when it is sent, with the name of the step. An order without a team is the usual case.
* **`give_role`** asks Management for the seven powerful roles and gives the others at once. The person who gets the role can never decide it. Rejecting or returning refuses it; withdrawing or ending it cancels the request. The rules of §8.1 are checked when asking and again at the approval. `grant_role` stays for the owner's command of §8.3. The API and screens for giving roles come with step 4.

## 10. Application design

```
platform/access/
  domain/          rules without Django: scope union, conflicts, validity, last administrator
  models.py        tables of §4 (business_team_customer lives in masters)
  catalogue.py     Permission, registry
  checker.py       AccessChecker → set_permission_checker()
  directory.py     AccessApproverDirectory → APPROVER_DIRECTORY
  services.py      commands: grant, revoke, delegate, team and role changes
  selectors.py     queries of the admin screens
  public.py        what other modules may import
  api/  management/commands/  migrations/
```

`access` may import `approvals`, `notifications`, `identity` and `tenancy`; none of them may import `access`. They reach it through the existing ports. `scoped()` and `ScopeColumns` are in the shared kernel (`infrastructure/scoping.py`) beside `has_permission`, and give nothing until this module installs its checker. Which team serves which buyer comes from `masters` through the `CustomerSource` port. Import-linter contracts hold these rules.

**Speed and freshness.** The first check in a request loads the person's roles, permissions, teams and scopes with one indexed query each and keeps them for that request only. Nothing is cached between requests, so a revoked role stops working at the next click, on every server.

**Checks without a company.** `has_permission(ctx, code)` with no company currently has no defined meaning. It means "in **every** company the person may enter". Filters use `scoped()`, which judges each company by itself.

### Corrections to existing code (done in step 2)

| Where | Now | Change |
|---|---|---|
| `ai/review.py` (`_locked`), `ai/worker.py` (`request_run`) | The view checks the permission in the company **selected on screen**; the service only checks that the person may enter the draft's company. A reviewer in FX with plain access to IG could change an IG draft | Check in the record's company |
| `documents/services.py` (`can_manage`) | The same | The same |
| `approvals/selectors.py` (`visible_requests`) | `approvals.view_all` without a company shows every company's requests | Judge each company by itself |
| `documents`, `ai` list views | Any signed-in user reads all documents and drafts of the company | `documents.view`, `ai.view_drafts` and `scoped()` |
| `identity` `provision_user` | Changes default access with a bulk update, which skips the audit log | Use the access service |

## 11. API

`/api/v1/me` gains `roles`, `permissions` (active company), `teams` and `needs_attention`. The web app uses them to hide what a person cannot do; the server always checks again.

| Endpoint | Purpose | Needs |
|---|---|---|
| `GET /access/users`, `GET /access/users/{id}` | Search; record with companies, roles, teams, scopes, delegations | `access.view` |
| `POST /access/users`, `PATCH /access/users/{id}`, `PUT /access/users/{id}/companies` | Create, disable, company access | `access.manage_users` |
| `POST /access/users/{id}/roles`, `POST /access/user-roles/{id}/revoke` | Grant, revoke | `access.grant_roles` |
| `POST /access/users/{id}/scopes`, `POST /access/data-scopes/{id}/revoke` | Extra team or customer | `access.grant_roles` |
| `GET /access/users/{id}/effective?company=` | What this person can do and see, and **which grant gives it** | `access.view` |
| `GET /access/roles`, `POST`, `PATCH`, `PUT …/permissions`, `GET /access/permissions` | Roles and catalogue | `access.view` / `access.manage_roles` |
| `GET /access/teams`, `POST`, `PATCH`, members and customers | Teams | signed in / `access.manage_teams` |
| `GET /access/delegations` (`?open=true`), `POST`, `POST …/{id}/end` ✔ | Own; others' with the permission | signed in / `access.manage_delegations` |
| `GET /access/delegations/options?delegator_id=&role=&company_id=` ✔ | What can be handed over, and to whom the rules allow it | signed in / `access.manage_delegations` |
| `GET /access/review`, `GET /access/review/export` | Access review | `access.view` |

Updates carry `row_version`; errors use the existing problem+json format. New codes: `role_conflict` (with the pair and reason), `self_access_change`, `last_administrator`, `grant_overlaps`, `service_account_role`, `nothing_to_hand_over`, `delegation_overlaps`.

## 12. Screens

Administration area, list and record pages as elsewhere in the ERP:

1. **Users** — list with company, role and team filters. Record with tabs Companies, Roles, Teams & data, Delegations, **Effective access**, History. "Add person" asks for name, e-mail, companies, role and team on one page.
2. **Roles** — permissions grouped by module, sensitive ones marked; compare two roles; people holding the role.
3. **Business teams** — members, customers, open records.
4. **Access review** — §8.4.
5. **Stand-ins** ✔ (`/approvals/stand-in`) — in the user menu and on the Approvals page: who, from, to, which approvals, reason. HR and administrators choose the approver first.

Menus, buttons and pages follow `/me`. A page opened without permission says which permission is missing and whom to ask.

**Notifications** (existing framework): role granted or revoked, grant waiting for approval, delegation started or ending tomorrow, grant ending in 7 days, emergency command used (cannot be switched off).

## 13. Tests

* **Domain:** scope union table of §6.1, validity on boundary days, each conflict pair, last administrator.
* **PostgreSQL:** overlaps refused by the database, RLS between groups, no DELETE through the API role, two administrators granting at once, safety-net trigger.
* **Every endpoint, every role:** one generated matrix of endpoint × role compared with a reviewed file. A new endpoint fails until someone states who may use it.
* **Leak tests** for list, record, search, export and audit history: other team, other customer, other company, masked field.
* **Approvals:** revoked role cannot decide; new holder and delegate reach waiting steps; escalation when nobody is left.
* **Existing suites** run with the real checker instead of the allow-all test doubles.
* **Load:** permission loading within 5 ms at 1,000 users with 20 grants each.

## 14. Delivery

Each step leaves `main` working. Until step 4 is complete, roles and teams outside the local demo are given with `manage.py grant_role` and in the database.

| Step | Content | Done when |
|---|---|---|
| 1 ✔ | `btree_gist` in Bicep, tables, RLS, trigger, catalogue, seeds for 18 roles and 7 teams, `sync_permissions`, `grant_role` | A first administrator exists in a fresh database |
| 2 ✔ | Checker, `scoped()`, corrections of §10, `/me`, endpoint matrix | No endpoint reads across company or team |
| 3 ✔ | Approver directory, delegation, engine changes of §9, `USER_ROLE` policy | All seeded policies find approvers; the revoked-role test passes |
| 4 | Access API and screens, notifications, access review | An administrator sets up a merchant without IT help |
| 5 | `localdemo/access.py` is deleted (✔, with step 3); user and team import with a dry run; developer guide | Demo script passes with seeded roles |

Columns on existing tables come with the step that uses them: team and customer on `core.document` and `ai.draft` in step 2, delegation on the approval tables in step 3. Codes marked *(new)* in §5.1 are declared when the code first checks them, so a role never shows a switch that does nothing.

**User import.** Built as the command `import_people`, which the administrator runs: see [People and sign-in](people-and-sign-in.md). As designed: names, e-mails, companies, roles and teams come from a spreadsheet the administrator uploads. It is checked first (unknown role, missing company, conflicts) and shown as a list before anything is written. The current user list has 30 people but **no company access filled in**, so that column must be completed first. No personal data is stored in the repository.

**Outside this module:** departments and reporting lines (HR), delegation created from an approved leave request (HR), external factory users, security in Power BI (uses the same rules through a view, with the reporting module).

## 15. Decisions needed

All five recommendations were accepted on 13 December 2026.

| # | Question | Recommendation |
|---|---|---|
| 1 | May System Administrators see business data? The role sheet says "full access" | **No.** They set up access; Management and Audit see everything. Since 14 December 2026 one login, the ERP owner's, also holds `FULL_ACCESS` (§7) |
| 2 | Must Management approve the grants marked in §7? | **Yes**, for those seven roles only. Merchants and others are granted at once |
| 3 | May merchants see other teams' orders? | **No**, own team only. Extra access per person, with an end date |
| 4 | Delegation: approvals only, at most 60 days? | **Yes.** Wider access is given openly as a role or scope |
| 5 | Who sees factory price and contract margin? | Factory price: the order's merchants and above, Commercial, Accounts, Audit. Margin: Management, Business Heads for their team, Accounts Head, Audit |

Needed from Fortunex before go-live, not before building: the named BH, MM and approvers per team (open since 18 November), who counts as Management for approvals, the buyers of Team Rupa and Team Arun (none in the buyer map), and each person's companies.
