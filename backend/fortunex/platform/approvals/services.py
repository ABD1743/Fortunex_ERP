"""Application services of the SOP approval engine (design §7.8).

Entry points used by business modules and the API:

* :func:`submit`            — send a document for approval (Sale Order, Costing, GMPO …)
* :func:`decide`            — approve, reject or return the current step
* :func:`withdraw`          — the requester takes a pending request back
* :func:`cancel_for_subject` — the owning module cancels (document deleted / superseded)
* :func:`refresh_approvers` — after roles, teams or stand-ins changed: who may decide what waits
* :func:`process_deadlines` — the same for every waiting step, then reminders and escalations
  (scheduled job, rule R41)

Every function runs in one transaction. Subject handlers and event subscribers run inside it,
so a document's status, the approval record, its audit rows and the notification outbox are
committed together or not at all.
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from fortunex.platform.approvals import events, registry
from fortunex.platform.approvals.deciders import Decider, Deciders, deciders_of
from fortunex.platform.approvals.domain.rules import (
    COMMENT_REQUIRED,
    DECISION_ACTION,
    DECISION_STEP_STATUS,
    DOC_TYPE_CODE,
    TERMINAL_DECISIONS,
    ActionType,
    ApproverSource,
    Decision,
    RequestStatus,
    StepStatus,
    attributes_errors,
    condition_matches,
)
from fortunex.platform.approvals.models import (
    ApprovalAction,
    ApprovalPolicy,
    ApprovalRequest,
    ApprovalStep,
    ApprovalStepApprover,
)
from fortunex.platform.identity.models import User
from fortunex.platform.tenancy.calendar import calendar_for
from fortunex.platform.tenancy.models import Company
from fortunex.shared_kernel.application.context import RequestContext, current_context
from fortunex.shared_kernel.application.events import publish
from fortunex.shared_kernel.domain.business_calendar import BusinessCalendar
from fortunex.shared_kernel.domain.errors import (
    AccessDenied,
    AuthenticationRequired,
    BusinessRuleViolation,
    ConcurrencyConflict,
    InvalidStateTransition,
    NotFound,
    ValidationFailed,
)

logger = logging.getLogger(__name__)

MAX_COMMENT = 2000
NOBODY_LEFT = "Nobody holds the approver role of this step any more, so it was escalated at once."


# --- errors -----------------------------------------------------------------------------------------
class NoApplicablePolicy(BusinessRuleViolation):
    code = "approval_policy_not_found"
    default_message = "No active approval policy applies to this document. Ask the ERP administrator."


class ApprovalAlreadyPending(BusinessRuleViolation):
    code = "approval_already_pending"
    default_message = "This document is already waiting for approval."


class NoEligibleApprover(BusinessRuleViolation):
    code = "no_eligible_approver"
    default_message = "Nobody can approve this step. Ask the ERP administrator to check the approvers."


class MakerCannotApprove(AccessDenied):
    code = "maker_cannot_approve"
    default_message = "You submitted this document, so you cannot decide on it (maker ≠ checker)."


class NotAnApprover(AccessDenied):
    code = "not_an_approver"
    default_message = "You are not an approver of the current step."


class DistinctApproverRequired(AccessDenied):
    code = "distinct_approver_required"
    default_message = (
        "You already decided an earlier step of this request; another approver must decide this one."
    )


class NotTheRequester(AccessDenied):
    code = "not_the_requester"
    default_message = "Only the person who submitted the request can withdraw it."


# --- commands ---------------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class SubmitApproval:
    doc_type: str
    subject_type: str
    subject_id: UUID
    subject_ref: str
    company_id: UUID
    subject_title: str = ""
    subject_path: str = ""
    attributes: Mapping[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class RefreshResult:
    changed: int = 0
    errors: int = 0


@dataclass(slots=True)
class DeadlineRunResult:
    refreshed: int = 0
    reminded: int = 0
    escalated: int = 0
    escalation_failed: int = 0
    errors: int = 0


# --- helpers ----------------------------------------------------------------------------------------
def _require_user() -> tuple[RequestContext, UUID]:
    ctx = current_context()
    if ctx is None or ctx.user_id is None:
        raise AuthenticationRequired()
    return ctx, ctx.user_id


def _clean_comment(comment: str | None) -> str:
    text = (comment or "").strip()
    if len(text) > MAX_COMMENT:
        raise ValidationFailed(details={"comment": [f"At most {MAX_COMMENT} characters."]})
    return text


def _validate_submission(cmd: SubmitApproval) -> None:
    errors: dict[str, list[str]] = {}
    if not DOC_TYPE_CODE.match(cmd.doc_type or ""):
        errors["doc_type"] = ["Use an upper-case code such as SALE_ORDER."]
    if not (cmd.subject_ref or "").strip():
        errors["subject_ref"] = ["The document number is required."]
    elif len(cmd.subject_ref) > 60:
        errors["subject_ref"] = ["At most 60 characters."]
    if len(cmd.subject_title or "") > 300:
        errors["subject_title"] = ["At most 300 characters."]
    path = cmd.subject_path or ""
    if path and (not path.startswith("/") or path.startswith("//") or len(path) > 300):
        errors["subject_path"] = ["Must be an application path starting with a single '/'."]
    attribute_problems = attributes_errors(cmd.attributes)
    if attribute_problems:
        errors["attributes"] = attribute_problems
    if errors:
        raise ValidationFailed(details=errors)
    registry.get_subject_handler(cmd.subject_type)  # raises UnknownSubjectType


def select_policy(*, group_id: UUID, doc_type: str, attributes: Mapping[str, Any]) -> ApprovalPolicy:
    """Highest-priority active policy of ``doc_type`` whose condition matches ``attributes``."""
    candidates = ApprovalPolicy.objects.filter(group_id=group_id, doc_type=doc_type, is_active=True)
    for policy in candidates.order_by("-priority", "code"):
        if condition_matches(policy.condition or {}, attributes):
            return policy
    raise NoApplicablePolicy(details={"doc_type": [f"No active policy matches {doc_type}."]})


def _calendar(request: ApprovalRequest, company: Company, moment: datetime) -> BusinessCalendar:
    location = request.calendar_location
    return calendar_for(
        group_id=company.group_id, location=location, company=company, from_date=moment.date()
    )


def _missing(step: ApprovalStep) -> NoEligibleApprover:
    return NoEligibleApprover(details={"step": [f"Step {step.step_no} ({step.name}) has no approver."]})


@dataclass(slots=True)
class _Change:
    """What a fresh look at who may decide changed for a waiting step."""

    added: Deciders = field(default_factory=dict)
    removed: list[UUID] = field(default_factory=list)


def _store_deciders(step: ApprovalStep, wanted: Deciders, now: datetime) -> _Change:
    change = _Change()
    rows = {row.user_id: row for row in step.approvers.all()}
    for user_id, row in rows.items():
        decider = wanted.get(user_id)
        if decider is None:
            if row.removed_at is None:
                row.removed_at = now
                row.save()
                change.removed.append(user_id)
            continue
        as_stored = (row.source, row.on_behalf_of_id)
        if row.removed_at is None and as_stored == (decider.source.value, decider.on_behalf_of):
            continue
        if row.removed_at is not None:
            change.added[user_id] = decider
        row.source, row.on_behalf_of_id, row.removed_at = decider.source.value, decider.on_behalf_of, None
        row.save()
    for user_id in sorted(set(wanted) - set(rows)):
        change.added[user_id] = wanted[user_id]
        ApprovalStepApprover.objects.create(
            company_id=step.company_id,
            step=step,
            user_id=user_id,
            source=wanted[user_id].source.value,
            on_behalf_of_id=wanted[user_id].on_behalf_of,
        )
    return change


def _stand_ins(deciders: Deciders) -> events.StandIns:
    return tuple((u, d.on_behalf_of) for u, d in sorted(deciders.items()) if d.on_behalf_of is not None)


def _in_words(change: _Change) -> str:
    """For the history, which is kept for ever: "Added: A (for B). Removed: C."."""
    people = {*change.added, *change.removed, *(d.on_behalf_of for d in change.added.values())}
    names = dict(User.objects.filter(pk__in=people - {None}).values_list("pk", "display_name"))
    added = [
        f"{names[u]} (for {names[d.on_behalf_of]})" if d.on_behalf_of else names[u]
        for u, d in change.added.items()
    ]
    parts = [("Added", sorted(added)), ("Removed", sorted(names[u] for u in change.removed))]
    return " ".join(f"{label}: {', '.join(who)}." for label, who in parts if who)


def _record(
    request: ApprovalRequest,
    action: ActionType,
    *,
    step: ApprovalStep | None = None,
    actor_id: UUID | None = None,
    on_behalf_of: UUID | None = None,
    comment: str = "",
    at: datetime | None = None,
) -> None:
    ApprovalAction.objects.create(
        company_id=request.company_id,
        request=request,
        step=step,
        action=action.value,
        actor_id=actor_id,
        on_behalf_of_id=on_behalf_of,
        comment=comment,
        occurred_at=at or timezone.now(),
    )


def _base_event(request: ApprovalRequest) -> dict[str, Any]:
    return {
        "request_id": request.pk,
        "company_id": request.company_id,
        "doc_type": request.doc_type,
        "subject_type": request.subject_type,
        "subject_id": request.subject_id,
        "subject_ref": request.subject_ref,
        "subject_path": request.subject_path,
    }


def _activate(
    request: ApprovalRequest,
    step: ApprovalStep,
    deciders: Deciders,
    calendar: BusinessCalendar,
    now: datetime,
) -> None:
    if not deciders and step.has_escalation:
        # The role lost its last holder since the request was sent: do not wait for a deadline
        # that nobody can meet.
        step.escalated_at = now
        deciders = deciders_of(request, step)
    if not deciders:
        raise _missing(step)
    step.status = StepStatus.PENDING.value
    step.activated_at = now
    step.due_at = calendar.deadline(now, step.due_business_days)
    step.escalate_at = (
        calendar.deadline_after(step.due_at, step.escalate_after_business_days)
        if step.has_escalation
        else None
    )
    step.save()
    _store_deciders(step, deciders, now)
    if step.escalated_at is not None:
        _record(request, ActionType.ESCALATED, step=step, comment=NOBODY_LEFT, at=now)
    request.current_step_no = step.step_no
    publish(
        events.ApprovalStepActivated(
            **_base_event(request),
            step_id=step.pk,
            step_no=step.step_no,
            step_name=step.name,
            approver_ids=tuple(sorted(deciders)),
            stand_ins=_stand_ins(deciders),
            due_at=_due_at(step),
        )
    )


def _complete(
    request: ApprovalRequest,
    status: RequestStatus,
    now: datetime,
    *,
    decided_by: UUID | None,
    comment: str,
    notify_subject: bool = True,
) -> None:
    request.status = status.value
    request.completed_at = now
    request.save()
    for step in request.steps.filter(status__in=[StepStatus.WAITING.value, StepStatus.PENDING.value]):
        step.status = StepStatus.CANCELLED.value
        step.save()
    if notify_subject:
        registry.get_subject_handler(request.subject_type).on_approval_completed(request)
    publish(
        events.ApprovalCompleted(
            **_base_event(request),
            status=status.value,
            requested_by_id=request.requested_by_id,
            decided_by_id=decided_by,
            comment=comment,
        )
    )


def _lock_request(request_id: UUID, expected_version: int | None) -> ApprovalRequest:
    request = (
        # Lock only this row: FOR UPDATE OF cannot name schema-qualified tables, and the
        # related rows are read afterwards (they are not changed here).
        ApprovalRequest.objects.select_for_update().filter(pk=request_id).first()
    )
    if request is None:
        raise NotFound()
    if expected_version is not None and request.row_version != expected_version:
        raise ConcurrencyConflict()
    if not request.is_pending:
        raise InvalidStateTransition(f"This request is already {request.status.lower()}.")
    return request


# --- use cases --------------------------------------------------------------------------------------
def submit(cmd: SubmitApproval) -> ApprovalRequest:
    """Send a document for approval. Raises if one is already pending for the same document."""
    ctx, user_id = _require_user()
    _validate_submission(cmd)
    if not ctx.can_access_company(cmd.company_id):
        raise AccessDenied("You do not have access to the company of this document.")

    with transaction.atomic():
        company = Company.objects.filter(pk=cmd.company_id).first()
        if company is None:
            raise NotFound("The company of this document does not exist.")
        if ApprovalRequest.objects.filter(
            subject_type=cmd.subject_type, subject_id=cmd.subject_id, status=RequestStatus.PENDING.value
        ).exists():
            raise ApprovalAlreadyPending()

        attributes = dict(cmd.attributes)
        policy = select_policy(group_id=company.group_id, doc_type=cmd.doc_type, attributes=attributes)
        definitions = list(policy.steps.order_by("step_no"))
        if not definitions:
            raise NoApplicablePolicy(f"Approval policy {policy.code} has no steps.")

        now = timezone.now()
        calendar = calendar_for(
            group_id=company.group_id,
            location=policy.calendar_location,
            company=company,
            from_date=now.date(),
        )
        request = ApprovalRequest(
            company=company,
            policy=policy,
            policy_code=policy.code,
            doc_type=cmd.doc_type,
            subject_type=cmd.subject_type,
            subject_id=cmd.subject_id,
            subject_ref=cmd.subject_ref.strip(),
            subject_title=(cmd.subject_title or "").strip(),
            subject_path=cmd.subject_path or "",
            attributes=attributes,
            status=RequestStatus.PENDING.value,
            current_step_no=definitions[0].step_no,
            requested_by_id=user_id,
            requested_at=now,
            calendar_location=policy.calendar_location,
            time_zone=str(calendar.time_zone),
        )
        try:
            with transaction.atomic():
                request.save()
        except IntegrityError as exc:  # a concurrent submission won the race
            raise ApprovalAlreadyPending() from exc

        steps = []
        for d in definitions:
            step = ApprovalStep(
                company=company,
                request=request,
                step_no=d.step_no,
                name=d.name,
                approver_type=d.approver_type,
                approver_roles=list(d.approver_roles),
                approver_scope=d.approver_scope,
                approver_user_id=d.approver_user_id,
                due_business_days=d.due_business_days,
                escalate_to_roles=list(d.escalate_to_roles),
                escalate_to_user_id=d.escalate_to_user_id,
                escalate_scope=d.escalate_scope,
                escalate_after_business_days=d.escalate_after_business_days,
                status=StepStatus.WAITING.value,
            )
            step.save()
            steps.append(step)

        # Fail now, not halfway through, if any step would have nobody to approve it.
        resolved = {s.step_no: deciders_of(request, s) for s in steps}
        missing = [f"Step {s.step_no} ({s.name})" for s in steps if not resolved[s.step_no]]
        if missing:
            raise NoEligibleApprover(details={"steps": missing})

        _record(request, ActionType.SUBMITTED, actor_id=user_id, at=now)
        _activate(request, steps[0], resolved[steps[0].step_no], calendar, now)
        request.save()
    return request


def _live(step: ApprovalStep) -> QuerySet[ApprovalStepApprover]:
    return step.approvers.filter(removed_at__isnull=True)


def _decided_before(request: ApprovalRequest, people: set[UUID]) -> bool:
    """One of them approved an earlier step, in person or through a stand-in."""
    return (
        ApprovalAction.objects.filter(request=request, action=ActionType.APPROVED.value)
        .filter(Q(actor_id__in=people) | Q(on_behalf_of_id__in=people))
        .exists()
    )


def decide(
    request_id: UUID, decision: Decision, *, expected_version: int | None, comment: str = ""
) -> ApprovalRequest:
    """Approve, reject or return the current step of a pending request."""
    _, user_id = _require_user()
    text = _clean_comment(comment)
    if decision in COMMENT_REQUIRED and not text:
        raise ValidationFailed(details={"comment": ["Give the reason, so the submitter can act on it."]})

    with transaction.atomic():
        request = _lock_request(request_id, expected_version)
        if user_id == request.requested_by_id:
            raise MakerCannotApprove()
        step = (
            ApprovalStep.objects.select_for_update()
            .filter(request=request, step_no=request.current_step_no, status=StepStatus.PENDING.value)
            .first()
        )
        if step is None:  # cannot happen while the request is PENDING; guard against bad data
            raise InvalidStateTransition("This request has no step waiting for a decision.")
        # Judged now, not when the step started: a role, team or stand-in may have ended since.
        me = deciders_of(request, step).get(user_id)
        if me is None:
            raise NotAnApprover()
        if request.policy.require_distinct_approvers and _decided_before(
            request, {user_id} if me.on_behalf_of is None else {user_id, me.on_behalf_of}
        ):
            raise DistinctApproverRequired()

        now = timezone.now()
        kept = {row.user_id: Decider(ApproverSource(row.source), row.on_behalf_of_id) for row in _live(step)}
        _store_deciders(step, {**kept, user_id: me}, now)  # the record shows in whose right
        step.status = DECISION_STEP_STATUS[decision].value
        step.decided_by_id = user_id
        step.decided_at = now
        step.decision_comment = text
        step.save()
        _record(
            request,
            DECISION_ACTION[decision],
            step=step,
            actor_id=user_id,
            on_behalf_of=me.on_behalf_of,
            comment=text,
            at=now,
        )

        if decision in TERMINAL_DECISIONS:
            _complete(request, TERMINAL_DECISIONS[decision], now, decided_by=user_id, comment=text)
            return request

        following = (
            ApprovalStep.objects.filter(request=request, step_no__gt=step.step_no).order_by("step_no").first()
        )
        if following is None:
            _complete(request, RequestStatus.APPROVED, now, decided_by=user_id, comment=text)
            return request

        _activate(
            request, following, deciders_of(request, following), _calendar(request, request.company, now), now
        )
        request.save()
    return request


def withdraw(request_id: UUID, *, expected_version: int | None, comment: str = "") -> ApprovalRequest:
    """The requester takes back a pending request (e.g. to correct the document)."""
    _, user_id = _require_user()
    text = _clean_comment(comment)
    with transaction.atomic():
        request = _lock_request(request_id, expected_version)
        if user_id != request.requested_by_id:
            raise NotTheRequester()
        now = timezone.now()
        _record(request, ActionType.CANCELLED, actor_id=user_id, comment=text, at=now)
        _complete(request, RequestStatus.CANCELLED, now, decided_by=user_id, comment=text)
    return request


def cancel_for_subject(subject_type: str, subject_id: UUID, *, reason: str) -> ApprovalRequest | None:
    """Cancel the pending request of a document on behalf of its module.

    The module already knows (it is cancelling), so its handler is not called back.
    """
    text = _clean_comment(reason)
    if not text:
        raise ValidationFailed(details={"reason": ["A reason is required."]})
    ctx = current_context()
    with transaction.atomic():
        pending = (
            ApprovalRequest.objects.filter(
                subject_type=subject_type, subject_id=subject_id, status=RequestStatus.PENDING.value
            )
            .values_list("pk", flat=True)
            .first()
        )
        if pending is None:
            return None
        request = _lock_request(pending, None)
        now = timezone.now()
        actor = ctx.user_id if ctx else None
        _record(request, ActionType.CANCELLED, actor_id=actor, comment=text, at=now)
        _complete(request, RequestStatus.CANCELLED, now, decided_by=actor, comment=text, notify_subject=False)
    return request


# --- changes of access while a step waits -----------------------------------------------------------
def refresh_approvers(
    *, roles: Collection[str] = (), people: Collection[UUID] = (), now: datetime | None = None
) -> RefreshResult:
    """Look again at who may decide the waiting steps of these roles and people.

    Called in the transaction that changed the access, so a new Business Head finds the orders that
    wait, at once. It reaches the companies this caller may enter; the scheduled job looks at every
    waiting step within minutes, and :func:`decide` checks again in any case.
    """
    if not roles and not people:
        return RefreshResult()
    concerned = Q(approvers__user_id__in=people, approvers__removed_at__isnull=True) | Q(
        approver_user_id__in=people
    )
    if roles:
        concerned |= Q(approver_roles__overlap=list(roles)) | Q(escalate_to_roles__overlap=list(roles))
    waiting = ApprovalStep.objects.filter(concerned, status=StepStatus.PENDING.value)
    return _refresh(list(waiting.values_list("pk", flat=True).distinct()), now or timezone.now())


def _refresh(step_ids: Iterable[UUID], now: datetime) -> RefreshResult:
    result = RefreshResult()
    for step_id in step_ids:
        try:
            if _refresh_step(step_id, now):
                result.changed += 1
        except Exception:  # one broken request must not keep the others from their approvers
            result.errors += 1
            logger.exception("Approvers could not be refreshed", extra={"step_id": str(step_id)})
    return result


def _refresh_step(step_id: UUID, now: datetime) -> bool:
    with transaction.atomic():
        step = _lock_due_step(step_id)
        if step is None:
            return False  # decided, or being decided, at this moment
        request = step.request
        wanted = deciders_of(request, step)
        change = _store_deciders(step, wanted, now)
        if change.added or change.removed:
            _record(request, ActionType.APPROVERS_CHANGED, step=step, comment=_in_words(change), at=now)
        if not wanted and step.has_escalation and step.escalated_at is None:
            _escalate_step(step, now, original=())
            return True
        if not wanted and change.removed:
            _unattended(request, step)
        if change.added:
            publish(
                events.ApprovalApproversAdded(
                    **_base_event(request),
                    step_id=step.pk,
                    step_name=step.name,
                    approver_ids=tuple(sorted(change.added)),
                    stand_ins=_stand_ins(change.added),
                    due_at=_due_at(step),
                )
            )
        return bool(change.added or change.removed)


def _unattended(request: ApprovalRequest, step: ApprovalStep) -> None:
    logger.error(
        "Nobody can decide an approval step",
        extra={"request_id": str(request.pk), "step_id": str(step.pk)},
    )
    publish(
        events.ApprovalUnattended(
            **_base_event(request),
            step_id=step.pk,
            step_name=step.name,
            roles=tuple(dict.fromkeys([*step.approver_roles, *step.escalate_to_roles])),
        )
    )


# --- deadlines (rule R41) ---------------------------------------------------------------------------
def process_deadlines(*, now: datetime | None = None, batch: int | None = None) -> DeadlineRunResult:
    """Send due reminders and escalations. Safe to run concurrently and repeatedly.

    Each step is handled in its own transaction with ``SKIP LOCKED``: a step being decided at
    this moment is left for the next run, and one failing step never blocks the others.
    """
    now = now or timezone.now()
    limit = batch or settings.FORTUNEX.get("APPROVAL_DEADLINE_BATCH", 500)
    result = DeadlineRunResult()

    # First who may decide, so that reminders go to the right people. A role, a membership or a
    # stand-in also starts and ends by its date, without anyone changing anything that day.
    waiting = ApprovalStep.objects.filter(status=StepStatus.PENDING.value).order_by("due_at")
    refreshed = _refresh(list(waiting.values_list("pk", flat=True)), now)
    result.refreshed, result.errors = refreshed.changed, refreshed.errors

    pending = ApprovalStep.objects.filter(status=StepStatus.PENDING.value)
    reminder_ids = list(
        pending.filter(reminded_at__isnull=True, due_at__lte=now)
        .order_by("due_at")
        .values_list("pk", flat=True)[:limit]
    )
    escalation_ids = list(
        pending.filter(escalated_at__isnull=True, escalate_at__lte=now)
        .order_by("escalate_at")
        .values_list("pk", flat=True)[:limit]
    )

    for step_id in reminder_ids:
        try:
            if _send_reminder(step_id, now):
                result.reminded += 1
        except Exception:
            result.errors += 1
            logger.exception("Approval reminder failed", extra={"step_id": str(step_id)})

    for step_id in escalation_ids:
        try:
            outcome = _escalate(step_id, now)
        except Exception:
            result.errors += 1
            logger.exception("Approval escalation failed", extra={"step_id": str(step_id)})
            continue
        if outcome is True:
            result.escalated += 1
        elif outcome is False:
            result.escalation_failed += 1
    return result


def _due_at(step: ApprovalStep) -> datetime:
    if step.due_at is None:  # PENDING steps always have one (CHECK constraint)
        raise InvalidStateTransition(f"Approval step {step.pk} has no deadline.")
    return step.due_at


def _lock_due_step(step_id: UUID) -> ApprovalStep | None:
    return (
        ApprovalStep.objects.select_for_update(skip_locked=True)
        .filter(pk=step_id, status=StepStatus.PENDING.value)
        .first()
    )


def _send_reminder(step_id: UUID, now: datetime) -> bool:
    with transaction.atomic():
        step = _lock_due_step(step_id)
        if step is None or step.reminded_at is not None:
            return False
        step.reminded_at = now
        step.save()
        request = step.request
        _record(request, ActionType.REMINDED, step=step, at=now)
        approvers = {r.user_id: r.on_behalf_of_id for r in _live(step)}
        publish(
            events.ApprovalReminderDue(
                **_base_event(request),
                step_id=step.pk,
                step_name=step.name,
                approver_ids=tuple(sorted(approvers)),
                stand_ins=tuple((u, a) for u, a in sorted(approvers.items()) if a is not None),
                due_at=_due_at(step),
            )
        )
    return True


def _escalate(step_id: UUID, now: datetime) -> bool | None:
    """True = escalated, False = nobody to escalate to (recorded), None = nothing to do."""
    with transaction.atomic():
        step = _lock_due_step(step_id)
        if step is None or step.escalated_at is not None:
            return None
        return _escalate_step(step, now, original=tuple(_live(step).values_list("user_id", flat=True)))


def _escalate_step(step: ApprovalStep, now: datetime, *, original: tuple[UUID, ...]) -> bool:
    """Let the escalation approvers decide too. Without ``original`` nobody else is left."""
    request = step.request
    step.escalated_at = now
    step.save()
    wanted = deciders_of(request, step)
    targets = _store_deciders(step, wanted, now).added
    if not targets:
        logger.error(
            "Approval escalation found no target",
            extra={"request_id": str(request.pk), "step_id": str(step.pk)},
        )
        _record(
            request,
            ActionType.ESCALATION_FAILED,
            step=step,
            comment="Nobody eligible to escalate to.",
            at=now,
        )
        if not wanted:
            _unattended(request, step)
        return False
    _record(
        request,
        ActionType.ESCALATED,
        step=step,
        comment=f"Escalated to {len(targets)} approver(s)." if original else NOBODY_LEFT,
        at=now,
    )
    publish(
        events.ApprovalEscalated(
            **_base_event(request),
            step_id=step.pk,
            step_name=step.name,
            escalated_to_ids=tuple(sorted(targets)),
            stand_ins=_stand_ins(targets),
            original_approver_ids=original,
            due_at=_due_at(step),
        )
    )
    return True
