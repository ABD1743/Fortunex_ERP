"""Application services of the SOP approval engine (design §7.8).

Entry points used by business modules and the API:

* :func:`submit`            — send a document for approval (Sale Order, Costing, GMPO …)
* :func:`decide`            — approve, reject or return the current step
* :func:`withdraw`          — the requester takes a pending request back
* :func:`cancel_for_subject` — the owning module cancels (document deleted / superseded)
* :func:`process_deadlines` — reminders and escalations (scheduled job, rule R41)

Every function runs in one transaction. Subject handlers and event subscribers run inside it,
so a document's status, the approval record, its audit rows and the notification outbox are
committed together or not at all.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from fortunex.platform.approvals import events, registry
from fortunex.platform.approvals.domain.rules import (
    COMMENT_REQUIRED,
    DECISION_ACTION,
    DECISION_STEP_STATUS,
    DOC_TYPE_CODE,
    TERMINAL_DECISIONS,
    ActionType,
    ApproverScope,
    ApproverSource,
    ApproverType,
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
from fortunex.platform.approvals.ports import get_approver_directory
from fortunex.platform.identity.models import UserCompanyAccess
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


class ApproverDirectoryUnavailable(BusinessRuleViolation):
    code = "approver_directory_unavailable"
    default_message = (
        "Approvers by role cannot be found yet: role management is not active. "
        "Use a policy step assigned to a named user."
    )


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
class DeadlineRunResult:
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


def _eligible(user_ids: Iterable[UUID], company_id: UUID, exclude: Iterable[UUID] = ()) -> list[UUID]:
    """Active users with valid access to the company today, minus ``exclude``."""
    wanted = set(user_ids) - set(exclude)
    if not wanted:
        return []
    today = timezone.localdate()
    found = (
        UserCompanyAccess.objects.filter(
            user_id__in=wanted, company_id=company_id, user__is_active=True, valid_from__lte=today
        )
        .exclude(valid_to__lt=today)
        .values_list("user_id", flat=True)
    )
    return sorted(set(found))


def _candidates(
    request: ApprovalRequest,
    *,
    approver_type: str,
    roles: Iterable[str],
    scope: str,
    user_id: UUID | None,
    group_id: UUID,
) -> set[UUID]:
    if approver_type == ApproverType.USER.value:
        return {user_id} if user_id else set()
    directory = get_approver_directory()
    if directory is None:
        raise ApproverDirectoryUnavailable()
    return set(
        directory.users_with_roles(
            group_id=group_id,
            company_id=request.company_id,
            roles=tuple(roles),
            scope=ApproverScope(scope),
            attributes=request.attributes or {},
        )
    )


def _assigned_approvers(request: ApprovalRequest, step: ApprovalStep, group_id: UUID) -> list[UUID]:
    candidates = _candidates(
        request,
        approver_type=step.approver_type,
        roles=step.approver_roles,
        scope=step.approver_scope,
        user_id=step.approver_user_id,
        group_id=group_id,
    )
    return _eligible(candidates, request.company_id, exclude=[request.requested_by_id])


def _escalation_approvers(request: ApprovalRequest, step: ApprovalStep, group_id: UUID) -> list[UUID]:
    candidates: set[UUID] = set()
    if step.escalate_to_roles:
        candidates |= _candidates(
            request,
            approver_type=ApproverType.ROLE.value,
            roles=step.escalate_to_roles,
            scope=step.escalate_scope,
            user_id=None,
            group_id=group_id,
        )
    if step.escalate_to_user_id:
        candidates.add(step.escalate_to_user_id)
    existing = step.approvers.values_list("user_id", flat=True)
    return _eligible(candidates, request.company_id, exclude=[request.requested_by_id, *existing])


def _record(
    request: ApprovalRequest,
    action: ActionType,
    *,
    step: ApprovalStep | None = None,
    actor_id: UUID | None = None,
    comment: str = "",
    at: datetime | None = None,
) -> None:
    ApprovalAction.objects.create(
        company_id=request.company_id,
        request=request,
        step=step,
        action=action.value,
        actor_id=actor_id,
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
    approver_ids: list[UUID],
    calendar: BusinessCalendar,
    now: datetime,
) -> None:
    if not approver_ids:
        raise NoEligibleApprover(details={"step": [f"Step {step.step_no} ({step.name}) has no approver."]})
    step.status = StepStatus.PENDING.value
    step.activated_at = now
    step.due_at = calendar.deadline(now, step.due_business_days)
    step.escalate_at = (
        calendar.deadline_after(step.due_at, step.escalate_after_business_days)
        if step.has_escalation
        else None
    )
    step.save()
    for user_id in approver_ids:
        ApprovalStepApprover.objects.create(
            company_id=request.company_id, step=step, user_id=user_id, source=ApproverSource.ASSIGNED.value
        )
    request.current_step_no = step.step_no
    publish(
        events.ApprovalStepActivated(
            **_base_event(request),
            step_id=step.pk,
            step_no=step.step_no,
            step_name=step.name,
            approver_ids=tuple(approver_ids),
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
        resolved = {s.step_no: _assigned_approvers(request, s, company.group_id) for s in steps}
        missing = [f"Step {s.step_no} ({s.name})" for s in steps if not resolved[s.step_no]]
        if missing:
            raise NoEligibleApprover(details={"steps": missing})

        _record(request, ActionType.SUBMITTED, actor_id=user_id, at=now)
        _activate(request, steps[0], resolved[steps[0].step_no], calendar, now)
        request.save()
    return request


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
        if not step.approvers.filter(user_id=user_id).exists():
            raise NotAnApprover()
        if (
            request.policy.require_distinct_approvers
            and ApprovalStep.objects.filter(request=request, decided_by_id=user_id)
            .exclude(pk=step.pk)
            .exists()
        ):
            raise DistinctApproverRequired()

        now = timezone.now()
        step.status = DECISION_STEP_STATUS[decision].value
        step.decided_by_id = user_id
        step.decided_at = now
        step.decision_comment = text
        step.save()
        _record(request, DECISION_ACTION[decision], step=step, actor_id=user_id, comment=text, at=now)

        if decision in TERMINAL_DECISIONS:
            _complete(request, TERMINAL_DECISIONS[decision], now, decided_by=user_id, comment=text)
            return request

        following = (
            ApprovalStep.objects.filter(request=request, step_no__gt=step.step_no).order_by("step_no").first()
        )
        if following is None:
            _complete(request, RequestStatus.APPROVED, now, decided_by=user_id, comment=text)
            return request

        group_id = request.company.group_id
        approvers = _assigned_approvers(request, following, group_id)
        _activate(request, following, approvers, _calendar(request, request.company, now), now)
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


# --- deadlines (rule R41) ---------------------------------------------------------------------------
def process_deadlines(*, now: datetime | None = None, batch: int | None = None) -> DeadlineRunResult:
    """Send due reminders and escalations. Safe to run concurrently and repeatedly.

    Each step is handled in its own transaction with ``SKIP LOCKED``: a step being decided at
    this moment is left for the next run, and one failing step never blocks the others.
    """
    now = now or timezone.now()
    limit = batch or settings.FORTUNEX.get("APPROVAL_DEADLINE_BATCH", 500)
    result = DeadlineRunResult()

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
        publish(
            events.ApprovalReminderDue(
                **_base_event(request),
                step_id=step.pk,
                step_name=step.name,
                approver_ids=tuple(step.approvers.values_list("user_id", flat=True)),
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
        request = step.request
        original = tuple(step.approvers.values_list("user_id", flat=True))
        try:
            targets = _escalation_approvers(request, step, request.company.group_id)
        except ApproverDirectoryUnavailable as exc:
            targets, reason = [], exc.message
        else:
            reason = "Nobody eligible to escalate to."
        step.escalated_at = now
        step.save()
        if not targets:
            logger.error(
                "Approval escalation found no target",
                extra={"request_id": str(request.pk), "step_id": str(step.pk), "reason": reason},
            )
            _record(request, ActionType.ESCALATION_FAILED, step=step, comment=reason, at=now)
            return False
        for user_id in targets:
            ApprovalStepApprover.objects.create(
                company_id=request.company_id,
                step=step,
                user_id=user_id,
                source=ApproverSource.ESCALATION.value,
            )
        _record(
            request,
            ActionType.ESCALATED,
            step=step,
            comment=f"Escalated to {len(targets)} approver(s).",
            at=now,
        )
        publish(
            events.ApprovalEscalated(
                **_base_event(request),
                step_id=step.pk,
                step_name=step.name,
                escalated_to_ids=tuple(targets),
                original_approver_ids=original,
                due_at=_due_at(step),
            )
        )
    return True
