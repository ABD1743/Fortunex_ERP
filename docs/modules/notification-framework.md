# Notification Framework — design and developer guide

**Status:** implemented in Sprint 1 (Phase 2, module 2, [roadmap](../architecture/07-phase2-roadmap.md#sprint-1-progress)) · **Code:** `backend/fortunex/platform/notifications/` · **Tables:** [DB design §7.17](../architecture/06-mvp-database-design.md#717-schema-core--notifications--implemented-sprint-1)

The framework tells people what needs them: an approval waiting, a deadline reached, an escalation, an outcome. Later it will also announce AI drafts ready for review and budget alerts. Every message lands in the person's **in-app inbox** (the bell in the top bar). It is also e-mailed from the Fortunex shared mailbox through Microsoft Graph, unless the person turned e-mail off for that kind of message.

## 1. AI automation analysis (required by [08 §9](../architecture/08-ai-native-architecture.md#9-definition-of-ready-for-every-business-module))

| Question | Answer for notifications |
|---|---|
| **Triggers:** which documents start automation? | None. Notifications are produced by platform and module **events**, not documents. AI Platform Core will be a *producer*: it will register `ai.draft_ready`, `ai.extraction_failed` and `ai.budget_alert` through the same API |
| **Fields:** which fields can AI fill? | None in this version. The text of every notification comes from a template in the producing module's code. A future AI daily digest would be an AI-written message; it would then carry the `[AI]` provenance columns and be labelled as AI-written in the UI. That is a design change for that sprint, not something allowed silently |
| **Rules:** what checks every message? | Recipients must be active ERP users with access to the message's company. One message per recipient per event (`dedupe_key`). E-mail follows the user's preferences unless the type is mandatory. Content is HTML-escaped, and links stay inside the ERP |
| **Human control:** what stays human? | **Nothing is sent outside the company.** Recipients are always ERP users, at their own Fortunex mailbox. Messages to buyers, suppliers, banks or forwarders belong to Document Automation and are always sent by a person ([08 §7](../architecture/08-ai-native-architecture.md#7-autonomy-levels-and-guardrails), "never L3"). Notifications inform people; they never decide anything |

## 2. How it works

```
producer (in its own transaction)             notification framework                     channels
─────────────────────────────────             ──────────────────────                     ────────
approval engine publishes ApprovalStepActivated
  → approvals/notifications.py (subscriber)
      → notify(Message(type, recipients, …)) ──► core.notification (one per recipient)  ──► in-app inbox (bell, page)
                                               └► core.notification_delivery EMAIL PENDING
                                                    (only if e-mail is configured and wanted)
                       job dispatch_notifications, every minute
                       (SKIP LOCKED, one transaction per delivery) ───────────────────────► Microsoft Graph sendMail
                       retries 1, 5, 15, 60, 240 min, then FAILED                             from the shared mailbox
```

* **Same transaction, no lost messages.** `notify()` writes inside the producer's transaction. If the approval decision rolls back, its notifications roll back too; if it commits, the notification is stored. This is the transactional-outbox pattern: the delivery row is the outbox.
* **At least once.** A delivery is marked SENT only after Graph accepts it. If the job stops between Graph's answer and the commit, that e-mail can be sent twice. Duplicates are rare; a lost approval alert is worse.
* **Retries.** A Graph 429 or 5xx, or a network error, retries after 1, 5, 15, 60 and then 240 minutes, using Graph's `Retry-After` when it is longer. Other 4xx errors (wrong mailbox, permission missing) fail at once. After 6 attempts the delivery is FAILED and stays visible in the delivery log.
* **No queue server.** A Container Apps job every minute is enough at 1,000 users. It needs no Redis and survives restarts, because the queue is the table. Celery (roadmap ticket 7) is no longer needed for notifications. It will be decided separately if AI Platform Core needs long-running workers.

## 3. Notification types

Each producing module registers its types in code. The type carries metadata; the producer renders the text.

| Code | Category | Sent to | E-mail |
|---|---|---|---|
| `approvals.step_waiting` | APPROVAL | approvers of the active step | on, user may turn off |
| `approvals.reminder` | APPROVAL | approvers, at the due time (R41) | on, user may turn off |
| `approvals.escalated` | APPROVAL | escalation approvers (normally Management), with the original approvers named | **mandatory** |
| `approvals.completed` | APPROVAL | the requester: approved, rejected, returned or withdrawn | on, user may turn off |

`register_type(NotificationType(code, category, label, description, email_default, email_mandatory))` is called in the module's `AppConfig.ready()`. An unknown type code is refused.

## 4. Using it from a module

```python
from fortunex.platform.notifications import services as notifications

notifications.notify(notifications.Message(
    type_code="approvals.step_waiting",
    recipient_ids=event.approver_ids,
    company_id=event.company_id,
    title=f"Approval needed: {event.subject_ref}",
    body=f"{doc_label} {event.subject_ref} is waiting for your approval ({event.step_name}). Due {due}.",
    link=f"/approvals/{event.request_id}",
    subject_type="core.approval_request",
    subject_id=event.request_id,
    dedupe_key=f"approval-step:{event.step_id}:waiting",
))
```

* Call it inside the producer's transaction. It never calls a network service.
* `dedupe_key` makes a repeated event harmless: a second call with the same key for the same recipient does nothing.
* `link` is a path inside the web app. E-mails turn it into a full URL using `FORTUNEX["WEB_BASE_URL"]`.
* Inactive users, service accounts and users without access to `company_id` are skipped and logged, never silently dropped.

## 5. API (`/api/v1/notifications`)

| Method & path | Purpose |
|---|---|
| `GET /` | My notifications, newest first. Filters: `unread=true`, `category` |
| `GET /summary` | `{"unread": n}` for the bell badge |
| `POST /{id}/read` | Mark one as read (idempotent) |
| `POST /read-all` | Mark all mine as read (optional `category`) |
| `GET /preferences` | Every type with my e-mail setting (`email`, `email_mandatory`) |
| `PUT /preferences` | `{"preferences": [{"type_code": …, "email": false}]}`; mandatory types refuse `false` |
| `GET /deliveries` | Delivery log for support (`status`, `channel` filters); needs `notifications.view_deliveries` |

## 6. Web screens

* **Bell** in the top bar: an unread badge, refreshed every minute, and a panel with the latest messages. Selecting a message opens its record and marks it read.
* **Notifications** page (`/notifications`): Unread and All tabs, plus Mark all as read.
* **Notification settings** (`/settings/notifications`): an e-mail switch per type. Mandatory types are shown locked.

## 7. Security and privacy

* Row-level security: a user can read and update **only their own** notifications and preferences, and only for companies they can still access. Delivery rows are group-scoped and readable only through the permission-checked delivery log.
* E-mail is sent with the API's **managed identity**, holding the Graph application permission `Mail.Send`. An Exchange **application access policy** restricts it to the notification mailbox only. No secret is stored.
* E-mail bodies contain the title, the text and a link, never attachments or document content. Anything else stays behind sign-in.
* Retention: read notifications are purged after 180 days and unread ones after 365; deliveries after 90 days (`purge_notifications`, daily).

## 8. Configuration

| Setting | Default | Meaning |
|---|---|---|
| `EMAIL_SENDER` | empty | Dotted path of the sender: `fortunex.platform.notifications.channels.graph.GraphEmailSender` in Azure, `…channels.console.ConsoleEmailSender` for local development. **Empty means in-app only**: no e-mail deliveries are created |
| `NOTIFY_MAILBOX` | empty | The shared mailbox e-mails are sent from (for example `erp-notifications@fortunex…`) |
| `WEB_BASE_URL` | `http://localhost:5173` | Used to build links in e-mails |
| `NOTIFY_DISPATCH_BATCH` | 200 | Deliveries per job run |

## 9. Later

* **Teams channel:** port the IT Service Desk's Teams adapter as a third channel ([08 §2.3](../architecture/08-ai-native-architecture.md#23-the-it-service-desk-dfortunex-ai)).
* **Daily digest:** one e-mail per person per day instead of one per event, as a preference.
* **Push notifications** for the mobile app.
