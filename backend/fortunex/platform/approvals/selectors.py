"""Read queries of the approval engine (inbox, request lists, what the user may do)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from django.db.models import F, Prefetch, Q, QuerySet

from fortunex.platform.approvals.domain.rules import ActionType, RequestStatus, StepStatus
from fortunex.platform.approvals.models import (
    ApprovalAction,
    ApprovalPolicyStep,
    ApprovalRequest,
    ApprovalStep,
    ApprovalStepApprover,
)
from fortunex.platform.approvals.permissions import VIEW_ALL
from fortunex.shared_kernel.application.authorization import record_scope
from fortunex.shared_kernel.application.context import RequestContext


def inbox(user_id: UUID) -> QuerySet[ApprovalStep]:
    """Steps waiting for this user's decision, most urgent first (all accessible companies)."""
    return (
        ApprovalStep.objects.filter(
            status=StepStatus.PENDING.value,
            approvers__user_id=user_id,
            approvers__removed_at__isnull=True,
            request__status=RequestStatus.PENDING.value,
        )
        .exclude(request__requested_by_id=user_id)
        .select_related("request", "request__company", "request__requested_by")
        .annotate(on_behalf_of_name=F("approvers__on_behalf_of__display_name"))
        .order_by("due_at", "request__requested_at")
    )


def _named(user_id: UUID) -> QuerySet[ApprovalStepApprover, Any]:
    """Requests with a step this person may decide or was an approver of when it was decided."""
    return ApprovalStepApprover.objects.filter(user_id=user_id, removed_at__isnull=True).values(
        "step__request_id"
    )


def roles_that_approve(group_id: UUID) -> set[str]:
    """Roles named as approver or for escalation in an active policy."""
    steps = ApprovalPolicyStep.objects.filter(policy__group_id=group_id, policy__is_active=True)
    return {
        role
        for pair in steps.values_list("approver_roles", "escalate_to_roles")
        for roles in pair
        for role in roles
    }


def people_named_as_approver(group_id: UUID) -> set[UUID]:
    """People an active policy names instead of a role."""
    steps = ApprovalPolicyStep.objects.filter(policy__group_id=group_id, policy__is_active=True)
    pairs = steps.values_list("approver_user_id", "escalate_to_user_id")
    return {person for pair in pairs for person in pair if person is not None}


def subjects_of_approver(user_id: UUID, subject_type: str) -> QuerySet[ApprovalRequest, Any]:
    """Ids of the documents of one kind this person decides or decided on (for a subquery)."""
    return ApprovalRequest.objects.filter(subject_type=subject_type, pk__in=_named(user_id)).values(
        "subject_id"
    )


def visible_requests(ctx: RequestContext) -> QuerySet[ApprovalRequest]:
    """Requests the user may open: their own and those they approve(d).

    Holders of ``approvals.view_all`` see every request of the companies where they hold it for
    all records. A request says nothing a screen could limit to a team, so a role that is limited
    to one gives no more than the person's own requests.
    """
    base = ApprovalRequest.objects.filter(company_id__in=ctx.company_ids)
    if ctx.user_id is None:
        return base.none()
    everything = [c for c in ctx.company_ids if record_scope(ctx, VIEW_ALL, company_id=c).everything]
    return base.filter(
        Q(company_id__in=everything) | Q(requested_by_id=ctx.user_id) | Q(pk__in=_named(ctx.user_id))
    )


def with_list_relations(qs: QuerySet[ApprovalRequest]) -> QuerySet[ApprovalRequest]:
    return qs.select_related("company", "requested_by").prefetch_related(
        Prefetch("steps", queryset=ApprovalStep.objects.order_by("step_no"))
    )


def with_detail_relations(qs: QuerySet[ApprovalRequest]) -> QuerySet[ApprovalRequest]:
    return qs.select_related("company", "requested_by").prefetch_related(
        Prefetch(
            "steps",
            queryset=ApprovalStep.objects.select_related("decided_by")
            .prefetch_related(
                Prefetch(
                    "approvers",
                    queryset=ApprovalStepApprover.objects.filter(removed_at__isnull=True)
                    .select_related("user", "on_behalf_of")
                    .order_by("created_at", "user__display_name"),
                )
            )
            .order_by("step_no"),
        ),
        Prefetch(
            "actions",
            queryset=ApprovalAction.objects.select_related("actor", "step", "on_behalf_of").order_by(
                "occurred_at", "created_at"
            ),
        ),
    )


def current_step(request: ApprovalRequest) -> ApprovalStep | None:
    for step in request.steps.all():  # prefetched
        if step.step_no == request.current_step_no:
            return step
    return None


def available_actions(request: ApprovalRequest, user_id: UUID) -> list[str]:
    """What the user can do now. Mirrors the checks in services; the server re-checks on POST."""
    if not request.is_pending:
        return []
    if request.requested_by_id == user_id:
        return ["withdraw"]
    step = current_step(request)
    if step is None or step.status != StepStatus.PENDING.value:
        return []
    mine = next((a for a in step.approvers.all() if a.user_id == user_id), None)
    if mine is None:
        return []
    if request.policy.require_distinct_approvers:
        me = {user_id, mine.on_behalf_of_id} - {None}
        if any(
            a.action == ActionType.APPROVED.value and me & {a.actor_id, a.on_behalf_of_id}
            for a in request.actions.all()
        ):
            return []
    return ["approve", "reject", "return"]
