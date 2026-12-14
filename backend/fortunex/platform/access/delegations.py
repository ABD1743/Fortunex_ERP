"""Standing in for an approver who is away (design §9).

Approvals only: the stand-in gets no permissions and no wider data, only the documents they are
asked to decide on. At most 60 days, one stand-in at a time, and a stand-in cannot pass it on. An
approver arranges it for themself; HR and administrators can do it for someone who is ill.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID

from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from fortunex.platform.access.domain.rules import (
    MAX_DELEGATION_DAYS,
    ConflictSeverity,
    Grant,
    Period,
    conflicts_of,
)
from fortunex.platform.access.models import Delegation, Role, UserRole
from fortunex.platform.access.notifications import tell_about_stand_in
from fortunex.platform.access.permissions import MANAGE_DELEGATIONS
from fortunex.platform.access.selectors import (
    active_grants,
    approver_grants,
    approvers,
    as_grant,
    companies_of,
    conflict_rules,
    is_approver,
)
from fortunex.platform.access.services import (
    RoleConflictFound,
    SelfAccessChange,
    clean_reason,
    lock_group,
)
from fortunex.platform.approvals import services as approvals
from fortunex.platform.identity.models import User, UserCompanyAccess
from fortunex.platform.tenancy.models import Company
from fortunex.shared_kernel.application.authorization import has_permission
from fortunex.shared_kernel.application.context import RequestContext, current_context
from fortunex.shared_kernel.domain.errors import (
    AccessDenied,
    AuthenticationRequired,
    BusinessRuleViolation,
    ConcurrencyConflict,
    InvalidStateTransition,
    NotFound,
    ValidationFailed,
)


class NothingToHandOver(BusinessRuleViolation):
    code = "nothing_to_hand_over"
    default_message = "This person approves nothing, so there is nothing to hand over."


class DelegationOverlaps(BusinessRuleViolation):
    code = "delegation_overlaps"
    default_message = "Someone already stands in for these approvals in this period. End that first."


@dataclass(frozen=True, slots=True)
class NewDelegation:
    delegate_id: UUID
    starts_on: date
    ends_on: date
    reason: str
    delegator_id: UUID | None = None  # None = oneself
    role_code: str | None = None  # None = every approval of the person
    company_id: UUID | None = None  # None = every company the stand-in may enter


@dataclass(frozen=True, slots=True)
class Options:
    """What the form offers for one approver."""

    roles: tuple[Role, ...]
    companies: tuple[Company, ...]
    people: tuple[User, ...]


def _signed_in() -> tuple[RequestContext, UUID, UUID]:
    ctx = current_context()
    if ctx is None or ctx.user_id is None or ctx.group_id is None:
        raise AuthenticationRequired()
    return ctx, ctx.user_id, ctx.group_id


def may_manage(ctx: RequestContext) -> bool:
    return has_permission(ctx, MANAGE_DELEGATIONS)


def visible_delegations(ctx: RequestContext) -> QuerySet[Delegation]:
    """Those that concern the person, or all for who arranges them."""
    rows = Delegation.objects.select_related("delegator", "delegate", "company", "role", "revoked_by")
    if not may_manage(ctx):
        rows = rows.filter(Q(delegator_id=ctx.user_id) | Q(delegate_id=ctx.user_id))
    return rows.order_by("-starts_on", "-created_at")


def _approver(ctx: RequestContext, user_id: UUID, group_id: UUID, wanted: UUID | None) -> User:
    if wanted not in (None, user_id) and not may_manage(ctx):
        raise AccessDenied("You can only arrange a stand-in for yourself.")
    person = User.objects.filter(pk=wanted or user_id, group_id=group_id, is_active=True).first()
    if person is None:
        raise NotFound("Person not found.")
    return person


def _conflicts(
    grants: list[UserRole], people: Collection[UUID], group_id: UUID, period: Period
) -> dict[UUID, str]:
    """Who of ``people`` may not stand in for a holder of these roles, and why (separation of duties)."""
    rules = conflict_rules(group_id)
    wanted = [Grant(g.role.code, g.company_id, period) for g in grants]
    held: dict[UUID, list[Grant]] = defaultdict(list)
    for row in active_grants(group_id).filter(user_id__in=people):
        held[row.user_id].append(as_grant(row))
    return {
        person: f"{rule.other(new.role)} and {new.role}: {rule.reason}"
        for person, roles in held.items()
        for new in wanted
        for rule in conflicts_of(new, roles, rules)
        if rule.severity == ConflictSeverity.BLOCK
    }


def options(
    delegator_id: UUID | None = None, role_code: str | None = None, company_id: UUID | None = None
) -> Options:
    """What can be handed over, and who may stand in. Empty when the person approves nothing."""
    ctx, user_id, group_id = _signed_in()
    person = _approver(ctx, user_id, group_id, delegator_id)
    if not is_approver(person):
        return Options((), (), ())
    grants = approver_grants(group_id, [person.pk])
    today = timezone.localdate()
    entered = companies_of(person, today)
    chosen = [g for g in grants if role_code in (None, g.role.code)]
    reach = {company_id} & entered if company_id else entered
    colleagues = User.objects.filter(
        pk__in=UserCompanyAccess.objects.filter(company_id__in=reach)
        .exclude(valid_to__lt=today)
        .values("user_id"),
        group_id=group_id,
        is_active=True,
        is_service_account=False,
    ).exclude(pk__in={person.pk, user_id} if person.pk != user_id else {person.pk})
    people = list(colleagues.order_by("display_name"))
    blocked = _conflicts(chosen, [p.pk for p in people], group_id, Period(today))
    return Options(
        roles=tuple({g.role.code: g.role for g in grants}.values()),
        companies=tuple(Company.objects.filter(pk__in=entered, is_active=True).order_by("code")),
        people=tuple(p for p in people if p.pk not in blocked),
    )


def approvers_to_choose(ctx: RequestContext) -> list[User]:
    """For who arranges stand-ins for others."""
    if ctx.group_id is None or ctx.user_id is None or not may_manage(ctx):
        return []
    return list(approvers(ctx.group_id).exclude(pk=ctx.user_id))


def _check_period(new: NewDelegation, today: date) -> None:
    errors: dict[str, list[str]] = {}
    if new.starts_on < today:
        errors["starts_on"] = ["The first day cannot be in the past."]
    if new.ends_on < new.starts_on:
        errors["ends_on"] = ["The last day is before the first."]
    elif new.ends_on - new.starts_on > timedelta(days=MAX_DELEGATION_DAYS):
        errors["ends_on"] = [f"At most {MAX_DELEGATION_DAYS} days. For longer, give the role openly."]
    if errors:
        raise ValidationFailed(details=errors)


@transaction.atomic
def create_delegation(new: NewDelegation) -> Delegation:
    ctx, user_id, group_id = _signed_in()
    reason = clean_reason(new.reason)
    today = timezone.localdate()
    _check_period(new, today)
    lock_group(group_id)
    delegator = _approver(ctx, user_id, group_id, new.delegator_id)
    if delegator.pk != user_id and new.delegate_id == user_id:
        raise SelfAccessChange("You cannot give yourself someone else's approvals.")
    if not is_approver(delegator):
        raise NothingToHandOver()
    grants = approver_grants(group_id, [delegator.pk])
    if new.role_code is not None:
        grants = [g for g in grants if g.role.code == new.role_code]
        if not grants:
            raise ValidationFailed(details={"role": ["The approver does not hold this role."]})

    delegate = User.objects.filter(
        pk=new.delegate_id, group_id=group_id, is_active=True, is_service_account=False
    ).first()
    if delegate is None or delegate.pk == delegator.pk:
        raise ValidationFailed(details={"delegate_id": ["Choose a colleague with an active account."]})
    shared = companies_of(delegator, today) & companies_of(delegate, today)
    if new.company_id is not None and new.company_id not in companies_of(delegator, today):
        raise ValidationFailed(details={"company_id": ["The approver has no access to this company."]})
    if not shared or (new.company_id is not None and new.company_id not in shared):
        raise ValidationFailed(details={"delegate_id": ["This person has no access to the company."]})
    blocked = _conflicts(grants, [delegate.pk], group_id, Period(new.starts_on, new.ends_on))
    if blocked:
        raise RoleConflictFound(
            "This person may not stand in for this approver.",
            details={"delegate_id": [blocked[delegate.pk]]},
        )

    role = grants[0].role if new.role_code is not None else None
    same = Delegation.objects.filter(
        delegator=delegator, revoked_at__isnull=True, starts_on__lte=new.ends_on, ends_on__gte=new.starts_on
    )
    if role is not None:  # "all approvals" meets every role, "all companies" every company
        same = same.filter(Q(role__isnull=True) | Q(role=role))
    if new.company_id is not None:
        same = same.filter(Q(company__isnull=True) | Q(company_id=new.company_id))
    if same.exists():
        raise DelegationOverlaps()

    row = Delegation.objects.create(
        group_id=group_id,
        delegator=delegator,
        delegate=delegate,
        company_id=new.company_id,
        role=role,
        starts_on=new.starts_on,
        ends_on=new.ends_on,
        reason=reason,
    )
    tell_about_stand_in(row, ended=False)
    approvals.refresh_approvers(people=[delegator.pk])
    return row


@transaction.atomic
def end_delegation(delegation_id: UUID, *, reason: str, expected_version: int) -> Delegation:
    """End it now. The approver themself, or who arranges stand-ins."""
    ctx, user_id, group_id = _signed_in()
    text = clean_reason(reason)
    lock_group(group_id)
    row = visible_delegations(ctx).filter(pk=delegation_id, group_id=group_id).first()
    if row is None:
        raise NotFound("Stand-in not found.")
    if row.delegator_id != user_id and not may_manage(ctx):
        raise AccessDenied("Only the approver can end this. Ask them, or an administrator.")
    if row.row_version != expected_version:
        raise ConcurrencyConflict()
    if row.revoked_at is not None or row.ends_on < timezone.localdate():
        raise InvalidStateTransition("This has already ended.")
    row.revoked_at = timezone.now()
    row.revoked_by_id = user_id
    row.revoke_reason = text
    row.save()
    tell_about_stand_in(row, ended=True)
    approvals.refresh_approvers(people=[row.delegator_id, row.delegate_id])
    return row
