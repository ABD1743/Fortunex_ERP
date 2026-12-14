# Approval Engine — developer guide

**Status:** implemented in Sprint 1 (Phase 2, [roadmap P2.1](../architecture/07-phase2-roadmap.md)) · **Code:** `backend/fortunex/platform/approvals/` · **Tables:** [DB design §7.8](../architecture/06-mvp-database-design.md)

One engine runs every SOP approval of the Fortunex Order Life Cycle: Sale Order (MER-03), order costing (MER-05 → MGT-02), BOM (AUD-01 → BH/MM), RMPO (MER-08), factory allocation (PRM-02), Sales Contract / GMPO (MGT-03), revisions (MER-11, X1), container costing (COM-04 → MGT-04), new parties and payments (ACC-04). It enforces the SOP timing rules R01–R05 and R41: approve on the day of entry; if still pending, remind the approver, then escalate to Management the next business day.

## How it works

```
business module            approval engine                                    approvers
───────────────            ───────────────                                    ─────────
submit(SubmitApproval) ──► select policy (doc type + condition, priority)
                           copy steps → activate step 1
                           (resolve approvers, due_at, escalate_at) ─► ApprovalStepActivated ─► inbox / e-mail
                                                       ◄── approve / reject / return (API)
                           next step … or outcome
on_approval_completed() ◄── APPROVED / REJECTED / RETURNED / CANCELLED  ─► ApprovalCompleted
                           job every 15 min: reminder at due_at ─────────► ApprovalReminderDue
                                             escalation at escalate_at ──► ApprovalEscalated
```

* **Policies** (`core.approval_policy` + steps) are group configuration, seeded from the ERP Entry SOP by `manage.py seed_approval_policies`. The highest-priority active policy whose `condition` matches the request attributes is used, e.g. `{"order_type": "CMPT"}`.
* **Steps are copied into the request** at submission, so editing a policy never changes a document already waiting.
* **Approvers are found by role and team** through the `ApproverDirectory`, together with their stand-ins, and stored in `core.approval_step_approver` for the inbox. Escalation adds the escalation approvers to the same step; they can then decide it.
* **The right to decide is checked again at the decision**, not read from the stored rows. A role, team or delegation that changes also refreshes the waiting steps (`services.refresh_approvers`, and the 15-minute job for changes by date). Former approvers are marked `removed_at`; the timeline shows "Approvers changed".
* **If nobody is left**, the step escalates at once. If the escalation role has nobody either, `ApprovalUnattended` is published and the administrators are told.
* **Deadlines use business days** of the policy's office calendar (Dhaka: Fri–Sat weekend, holidays from `core.business_holiday`, day ends 18:00 local). `due_business_days = 0` means the same day; `escalate_after_business_days = 1` means the next day.

## Rules the engine enforces

| Rule | Where |
|---|---|
| Maker ≠ checker: the requester is never an approver, not even through escalation or a role they hold | `deciders.never_decide` |
| The person a request is about cannot decide it either (attribute `beneficiary_user_id`, used for roles) | `deciders.never_decide` |
| One person cannot decide two steps of one request, nor through a stand-in (policy flag `require_distinct_approvers`, default on) | `decide` |
| A stand-in decides only what the approver could decide; the timeline keeps both names | `deciders.deciders_of` |
| At most one pending request per document | partial unique index + `ApprovalAlreadyPending` |
| Reject and return need a reason | `decide`, the web dialog |
| A stale screen cannot decide: every decision sends the request `row_version` | `decide` → 409 `concurrency_conflict` |
| Approvers must be active and have access to the document's company | `deciders.eligible` |
| Requests are visible only within the user's companies (RLS), and only to the requester and approvers unless the user holds `approvals.view_all` | migration 0002, `selectors.visible_requests` |
| The timeline (`core.approval_action`) cannot be edited or deleted | database trigger |

## Using it from a business module

**1. Register the document type** in the module's `AppConfig.ready()`:

```python
from fortunex.platform.approvals.registry import register_subject_handler

class SaleOrderApprovalHandler:
    def on_approval_completed(self, request):
        order = SaleOrder.objects.select_for_update().get(pk=request.subject_id)
        if request.status == "APPROVED":
            order.mark_approved()
        elif request.status in ("REJECTED", "RETURNED", "CANCELLED"):
            order.back_to_draft(reason=request.status)
        order.save()

register_subject_handler("mer.sale_order", SaleOrderApprovalHandler())
```

The handler runs inside the decision's transaction. If it raises, the decision is rolled back and the approver sees the error.

**2. Submit** from the module's own service (never from a generic endpoint):

```python
from fortunex.platform.approvals import services

services.submit(services.SubmitApproval(
    doc_type="SALE_ORDER",
    subject_type="mer.sale_order",
    subject_id=order.pk,
    subject_ref=order.order_no,                     # shown in the inbox
    subject_title=f"{order.customer.code} · {order.season.code}",
    subject_path=f"/merchandising/sale-orders/{order.pk}",
    company_id=order.company_id,
    attributes={"business_team_id": str(order.business_team_id), "order_type": order.order_type},
))
```

`attributes` drive policy conditions and the `BUSINESS_TEAM` approver scope. Keep them flat, using scalar values.

**3. Cancel** when the document goes away: `services.cancel_for_subject("mer.sale_order", order.pk, reason="Order deleted")`. Your handler is not called back.

**4. React to events** (the notification framework will do this) with `fortunex.shared_kernel.application.events.subscribe(ApprovalStepActivated, handler)`. Subscribers run inside the transaction, so they must only write to the database (the outbox), never call external services.

## API (`/api/v1/approvals`)

| Method & path | Purpose |
|---|---|
| `GET /inbox` | Steps waiting for me, most urgent first (`doc_type`, `company_id` filters) |
| `GET /requests?box=submitted\|handled\|all&status=&doc_type=` | Request lists |
| `GET /requests/{id}` | Detail with steps, approvers, timeline and `available_actions` for the caller |
| `POST /requests/{id}/approve` · `/reject` · `/return` · `/withdraw` | Body `{"row_version": n, "comment": "…"}`; reject/return need a comment |
| `GET /policies`, `GET /policies/{id}` | Everyone can read |
| `POST /policies`, `PUT /policies/{id}` | Need `approvals.manage_policies`; deactivate rather than delete |
| `GET /api/v1/tenancy/holidays` · `POST` · `DELETE /{id}` | Business calendar; writing needs `tenancy.manage_calendar` |

Errors are RFC 9457 problems with stable codes: `maker_cannot_approve`, `not_an_approver`, `distinct_approver_required`, `approval_already_pending`, `approval_policy_not_found`, `no_eligible_approver`, `approver_directory_unavailable`, `concurrency_conflict`, `invalid_state_transition`.

## Web screens

* **Workspace → Approvals** (`/approvals`): tabs *Waiting for me*, *Submitted by me* and *Handled by me*, with deadline chips (On time / Due soon / Overdue / Escalated).
* **Approval record** (`/approvals/{id}`): document header, steps with approvers and deadlines, history, and Approve / Reject / Return / Withdraw commands. Reject and return require a reason. If someone else acted first, the page reloads the latest version and says so.
* **Administration → Approval policies**: the SOP policies, read-only until role management lands.

## Dependencies supplied by other modules

| Seam | Today | Supplied by |
|---|---|---|
| `ApproverDirectory` (`settings.FORTUNEX["APPROVER_DIRECTORY"]`): who holds a role in a team, company or group | Supplied: `access.directory.AccessApproverDirectory`, see [Role & Data Scope §9](role-and-data-scope.md#9-approvals) | Role & Data Scope module (step 3) |
| Permission checker (`shared_kernel.application.authorization`) | Supplied | Role & Data Scope module (step 2) |
| Event subscribers | Supplied | [Notification Framework](notification-framework.md) |

## Operations

* `manage.py process_approval_deadlines` runs every 15 minutes as the Container Apps job `caj-<env>-approval-deadlines`. It first refreshes the approvers of all waiting steps, then reminds and escalates. It is idempotent: each reminder and escalation is sent once, and concurrent runs skip rows another run has locked. A run with errors exits non-zero, so it shows as failed in Azure Monitor.
* `manage.py seed_approval_policies` runs in the pre-deploy migrate job. It creates missing SOP policies and never overwrites an edited one unless `--reset` is given.
* Settings: `BUSINESS_DAY_END` (default `18:00`), `APPROVER_DIRECTORY`, `APPROVAL_DEADLINE_BATCH` (default 500).
