"""Read queries of the approval engine (inbox, request lists, what the user may do)."""

from __future__ import annotations

from uuid import UUID

from django.db.models import Prefetch, Q, QuerySet

from fortunex.platform.approvals.domain.rules import RequestStatus, StepStatus
from fortunex.platform.approvals.models import (
    ApprovalAction,
    ApprovalRequest,
    ApprovalStep,
    ApprovalStepApprover,
)
from fortunex.platform.approvals.permissions import VIEW_ALL
from fortunex.shared_kernel.application.authorization import has_permission
from fortunex.shared_kernel.application.context import RequestContext


def inbox(user_id: UUID) -> QuerySet[ApprovalStep]:
    """Steps waiting for this user's decision, most urgent first (all accessible companies)."""
    return (
        ApprovalStep.objects.filter(
            status=StepStatus.PENDING.value,
            approvers__user_id=user_id,
            request__status=RequestStatus.PENDING.value,
        )
        .exclude(request__requested_by_id=user_id)
        .select_related("request", "request__company", "request__requested_by")
        .order_by("due_at", "request__requested_at")
    )


def visible_requests(ctx: RequestContext) -> QuerySet[ApprovalRequest]:
    """Requests the user may open: their own and those they approve(d).

    Holders of ``approvals.view_all`` see every request of their companies. Company isolation
    itself is enforced by row-level security.
    """
    base = ApprovalRequest.objects.all()
    if ctx.user_id is None:
        return base.none()
    if has_permission(ctx, VIEW_ALL):
        return base
    involved = ApprovalStepApprover.objects.filter(user_id=ctx.user_id).values("step__request_id")
    return base.filter(Q(requested_by_id=ctx.user_id) | Q(pk__in=involved))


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
                Prefetch("approvers", queryset=ApprovalStepApprover.objects.select_related("user"))
            )
            .order_by("step_no"),
        ),
        Prefetch(
            "actions",
            queryset=ApprovalAction.objects.select_related("actor", "step").order_by(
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
    if not any(a.user_id == user_id for a in step.approvers.all()):
        return []
    if request.policy.require_distinct_approvers and any(
        s.decided_by_id == user_id for s in request.steps.all() if s.pk != step.pk
    ):
        return []
    return ["approve", "reject", "return"]
