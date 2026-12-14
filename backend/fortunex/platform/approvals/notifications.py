"""What the approval engine tells people, through the notification framework.

Subscribed to the engine's own events in ``ApprovalsConfig.ready()``. Handlers run inside the
transaction that published the event, so a rolled-back decision sends nothing.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from fortunex.platform.approvals.domain.rules import RequestStatus
from fortunex.platform.approvals.events import (
    ApprovalApproversAdded,
    ApprovalCompleted,
    ApprovalEscalated,
    ApprovalEvent,
    ApprovalReminderDue,
    ApprovalStepActivated,
    StandIns,
)
from fortunex.platform.approvals.models import ApprovalRequest
from fortunex.platform.identity.models import User
from fortunex.platform.notifications.domain.rules import Category
from fortunex.platform.notifications.services import Message, notify
from fortunex.platform.notifications.types import NotificationType, register_type
from fortunex.shared_kernel.application.events import subscribe

STEP_WAITING = "approvals.step_waiting"
REMINDER = "approvals.reminder"
ESCALATED = "approvals.escalated"
COMPLETED = "approvals.completed"

TYPES = (
    NotificationType(
        STEP_WAITING,
        Category.APPROVAL,
        "Approval waiting for me",
        "A document needs your approval.",
    ),
    NotificationType(
        REMINDER,
        Category.APPROVAL,
        "Approval due",
        "An approval waiting for you reached its deadline (SOP: approve on the day of entry).",
    ),
    NotificationType(
        ESCALATED,
        Category.APPROVAL,
        "Approval escalated to me",
        "An approval was not decided in time and was escalated to you.",
        email_default=True,
        email_mandatory=True,
    ),
    NotificationType(
        COMPLETED,
        Category.APPROVAL,
        "My approval request decided",
        "A document you sent for approval was approved, rejected, returned or withdrawn.",
    ),
)

_DOC_LABELS = {
    "SALES_CONTRACT": "Sales contract / GMPO",
    "SALES_CONTRACT_REVISION": "Sales contract revision",
    "BOM": "BOM",
    "RMPO": "RMPO",
    "USER_ROLE": "Role",
}
_OUTCOME = {
    RequestStatus.APPROVED.value: "approved",
    RequestStatus.REJECTED.value: "rejected",
    RequestStatus.RETURNED.value: "returned for correction",
    RequestStatus.CANCELLED.value: "withdrawn",
}


def doc_label(doc_type: str) -> str:
    return _DOC_LABELS.get(doc_type, doc_type.replace("_", " ").capitalize())


def _when(moment: datetime, request_id: UUID) -> str:
    tz_name = ApprovalRequest.objects.filter(id=request_id).values_list("time_zone", flat=True).first()
    local = moment.astimezone(ZoneInfo(tz_name)) if tz_name else moment
    return local.strftime("%d %b %Y %H:%M")


def _names(user_ids: Iterable[UUID | None]) -> str:
    names = sorted(User.objects.filter(id__in=user_ids).values_list("display_name", flat=True))
    return ", ".join(names) or "the approvers"


def _common(event: ApprovalEvent) -> dict[str, Any]:
    return {
        "company_id": event.company_id,
        "link": f"/approvals/{event.request_id}",
        "subject_type": "core.approval_request",
        "subject_id": event.request_id,
    }


def _tell(recipient_ids: tuple[UUID, ...], stand_ins: StandIns, *, body: str, **message: Any) -> None:
    """The message to the approvers; stand-ins also read for whom they decide."""
    for_whom: dict[UUID, list[UUID]] = defaultdict(list)
    for person, approver in stand_ins:
        for_whom[approver].append(person)
    own = set(recipient_ids) - {person for person, _ in stand_ins}
    notify(Message(recipient_ids=tuple(sorted(own)), body=body, **message))
    for approver, people in sorted(for_whom.items()):
        text = f"{body}\n\nYou stand in for {_names([approver])}."
        notify(Message(recipient_ids=tuple(people), body=text, **message))


def on_step_activated(event: ApprovalStepActivated | ApprovalApproversAdded) -> None:
    _tell(
        event.approver_ids,
        event.stand_ins,
        type_code=STEP_WAITING,
        title=f"Approval needed: {doc_label(event.doc_type)} {event.subject_ref}",
        body=(
            f"{event.step_name} is waiting for your decision. Due {_when(event.due_at, event.request_id)}."
        ),
        dedupe_key=f"approval-step:{event.step_id}:waiting",
        **_common(event),
    )


def on_reminder(event: ApprovalReminderDue) -> None:
    _tell(
        event.approver_ids,
        event.stand_ins,
        type_code=REMINDER,
        title=f"Approval due now: {doc_label(event.doc_type)} {event.subject_ref}",
        body=(
            f"{event.step_name} was due {_when(event.due_at, event.request_id)}. "
            "If it is still pending next business day it escalates to Management."
        ),
        dedupe_key=f"approval-step:{event.step_id}:reminder",
        **_common(event),
    )


def on_escalated(event: ApprovalEscalated) -> None:
    _tell(
        event.escalated_to_ids,
        event.stand_ins,
        type_code=ESCALATED,
        title=f"Escalated to you: {doc_label(event.doc_type)} {event.subject_ref}",
        body=(
            f"{event.step_name} was due {_when(event.due_at, event.request_id)} and is still pending "
            f"with {_names(event.original_approver_ids)}. You can now decide it."
            if event.original_approver_ids
            else f"Nobody else can decide {event.step_name} at present. "
            f"Due {_when(event.due_at, event.request_id)}."
        ),
        dedupe_key=f"approval-step:{event.step_id}:escalated",
        **_common(event),
    )


def on_completed(event: ApprovalCompleted) -> None:
    if event.decided_by_id is not None and event.decided_by_id == event.requested_by_id:
        return  # the requester withdrew it themselves
    outcome = _OUTCOME.get(event.status, event.status.lower())
    by = f" by {_names([event.decided_by_id])}" if event.decided_by_id else ""
    body = f"Your {doc_label(event.doc_type).lower()} {event.subject_ref} was {outcome}{by}."
    if event.comment:
        body += f"\n\nComment: {event.comment}"
    notify(
        Message(
            type_code=COMPLETED,
            recipient_ids=(event.requested_by_id,),
            title=f"{doc_label(event.doc_type)} {event.subject_ref} {outcome}",
            body=body,
            dedupe_key=f"approval-request:{event.request_id}:completed",
            **_common(event),
        )
    )


def install() -> None:
    """Register the types and subscribe the handlers. Idempotent."""
    for kind in TYPES:
        register_type(kind)
    subscribe(ApprovalStepActivated, on_step_activated)
    subscribe(ApprovalApproversAdded, on_step_activated)
    subscribe(ApprovalReminderDue, on_reminder)
    subscribe(ApprovalEscalated, on_escalated)
    subscribe(ApprovalCompleted, on_completed)
