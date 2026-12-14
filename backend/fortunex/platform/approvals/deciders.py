"""Who may decide a step, worked out from today's roles, teams and stand-ins.

Used when a step starts, when access changes, and once more at the decision itself: the rows of
``core.approval_step_approver`` say who was told, this says who still may.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from django.utils import timezone

from fortunex.platform.approvals.domain.rules import (
    BENEFICIARY_ATTRIBUTE,
    ApproverScope,
    ApproverSource,
    ApproverType,
)
from fortunex.platform.approvals.models import ApprovalRequest, ApprovalStep
from fortunex.platform.approvals.ports import ApproverDirectory, get_approver_directory
from fortunex.platform.identity.models import UserCompanyAccess
from fortunex.shared_kernel.domain.errors import BusinessRuleViolation


class ApproverDirectoryUnavailable(BusinessRuleViolation):
    code = "approver_directory_unavailable"
    default_message = (
        "Approvers by role cannot be found: role management is not active. "
        "Use a policy step assigned to a named user."
    )


@dataclass(frozen=True, slots=True)
class Decider:
    source: ApproverSource
    on_behalf_of: UUID | None = None


Deciders = dict[UUID, Decider]


def never_decide(request: ApprovalRequest) -> set[UUID]:
    """Maker ≠ checker, and nobody approves what is given to themself (a role, for example)."""
    barred = {request.requested_by_id}
    beneficiary = (request.attributes or {}).get(BENEFICIARY_ATTRIBUTE)
    if beneficiary:
        barred.add(UUID(str(beneficiary)))
    return barred


def eligible(user_ids: Iterable[UUID], request: ApprovalRequest) -> set[UUID]:
    """Those who are active, may enter the request's company today and may decide it at all."""
    wanted = set(user_ids) - never_decide(request)
    if not wanted:
        return set()
    today = timezone.localdate()
    return set(
        UserCompanyAccess.objects.filter(
            user_id__in=wanted,
            company_id=request.company_id,
            user__is_active=True,
            valid_from__lte=today,
        )
        .exclude(valid_to__lt=today)
        .values_list("user_id", flat=True)
    )


def _find(
    request: ApprovalRequest,
    directory: ApproverDirectory | None,
    *,
    source: ApproverSource,
    roles: tuple[str, ...],
    scope: str,
    user_id: UUID | None,
) -> Deciders:
    """The holders of the roles and the named person, with everyone standing in for them."""
    group_id = request.company.group_id
    attributes = request.attributes or {}
    candidates = {user_id} if user_id else set()
    if roles and directory is not None:
        candidates |= directory.users_with_roles(
            group_id=group_id,
            company_id=request.company_id,
            roles=roles,
            scope=ApproverScope(scope),
            attributes=attributes,
        )
    own = eligible(candidates, request)
    if not own or directory is None:
        return {u: Decider(source) for u in own}
    # Only for approvers who could decide themselves: the stand-in of the requester gains nothing.
    stand_ins = directory.stand_ins(
        group_id=group_id,
        company_id=request.company_id,
        approvers=own,
        roles=roles,
        scope=ApproverScope(scope),
        attributes=attributes,
    )
    found = {
        u: Decider(ApproverSource.DELEGATION, stand_ins[u]) for u in eligible(set(stand_ins) - own, request)
    }
    return {**found, **{u: Decider(source) for u in own}}


def deciders_of(request: ApprovalRequest, step: ApprovalStep) -> Deciders:
    """Everyone who may decide the step now. One's own right counts before standing in."""
    directory = get_approver_directory()
    by_role = step.approver_type == ApproverType.ROLE.value
    if by_role and directory is None:
        raise ApproverDirectoryUnavailable()
    assigned = _find(
        request,
        directory,
        source=ApproverSource.ASSIGNED,
        roles=tuple(step.approver_roles) if by_role else (),
        scope=step.approver_scope,
        user_id=None if by_role else step.approver_user_id,
    )
    if step.escalated_at is None or not step.has_escalation:
        return assigned
    escalated = _find(
        request,
        directory,
        source=ApproverSource.ESCALATION,
        roles=tuple(step.escalate_to_roles),
        scope=step.escalate_scope,
        user_id=step.escalate_to_user_id,
    )
    everyone = dict(assigned)
    for user_id, decider in escalated.items():
        known = everyone.get(user_id)
        if known is None or known.source == ApproverSource.DELEGATION != decider.source:
            everyone[user_id] = decider
    return everyone
