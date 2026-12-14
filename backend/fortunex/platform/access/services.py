"""Give and end roles (design: docs/modules/role-and-data-scope.md §8).

The rules here hold for every caller: the owner command, the API and the approval handler. They run
with the group's row locked, so two administrators cannot create a forbidden combination, or end the
last two administrators, at the same moment.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from fortunex.platform.access.domain.rules import (
    LIVE_STATUSES,
    MAX_REASON,
    MIN_REASON,
    Conflict,
    ConflictSeverity,
    Grant,
    GrantStatus,
    Period,
    ScopeType,
    conflicts_of,
    is_lasting_administrator,
)
from fortunex.platform.access.domain.standard import SYSTEM_ADMIN
from fortunex.platform.access.models import Role, UserRole
from fortunex.platform.access.role_approval import SUBJECT_TYPE, ask_for_approval
from fortunex.platform.access.selectors import as_grant, companies_of, conflict_rules, grants_in_force
from fortunex.platform.approvals import services as approvals
from fortunex.platform.identity.models import User
from fortunex.platform.tenancy.models import TenantGroup
from fortunex.shared_kernel.application.context import current_context
from fortunex.shared_kernel.domain.errors import (
    AccessDenied,
    BusinessRuleViolation,
    InvalidStateTransition,
    NotFound,
    ValidationFailed,
)

LIVE = sorted(s.value for s in LIVE_STATUSES)


class SelfAccessChange(AccessDenied):
    code = "self_access_change"
    default_message = "You cannot change your own access. Ask another administrator."


class RoleConflictFound(BusinessRuleViolation):
    code = "role_conflict"
    default_message = "One person may not hold these roles together."


class GrantOverlaps(BusinessRuleViolation):
    code = "grant_overlaps"
    default_message = "The person already holds this role for this company in the same period."


class ServiceAccountRole(BusinessRuleViolation):
    code = "service_account_role"
    default_message = "A service account cannot hold a role that approves or gives access."


class LastAdministrator(BusinessRuleViolation):
    code = "last_administrator"
    default_message = "This is the last System Administrator. Appoint another one first."


@dataclass(frozen=True, slots=True)
class RoleGrant:
    user_id: UUID
    role_code: str
    reason: str
    company_id: UUID | None = None
    scope_type: ScopeType | None = None
    valid_from: date | None = None
    valid_to: date | None = None


@dataclass(frozen=True, slots=True)
class GrantResult:
    grant: UserRole
    warnings: tuple[Conflict, ...] = ()


def clean_reason(text: str) -> str:
    cleaned = " ".join((text or "").split())
    if not MIN_REASON <= len(cleaned) <= MAX_REASON:
        raise ValidationFailed(
            details={"reason": [f"Give the reason in {MIN_REASON} to {MAX_REASON} characters."]}
        )
    return cleaned


def lock_group(group_id: UUID) -> None:
    """Changes of access happen one at a time per group; they are rare and quick."""
    TenantGroup.objects.select_for_update().get(pk=group_id)


def _person(user_id: UUID, group_id: UUID) -> User:
    user = User.objects.filter(pk=user_id, group_id=group_id).first()
    if user is None:
        raise NotFound("Person not found.")
    ctx = current_context()
    if ctx is not None and ctx.user_id == user.pk:
        raise SelfAccessChange()
    return user


def _refuse_conflicts(
    new: Grant, user_id: UUID, group_id: UUID, *, besides: UserRole | None = None
) -> list[Conflict]:
    """The warnings. Raises when one person may not hold the roles together."""
    held = UserRole.objects.filter(user_id=user_id, status__in=LIVE).select_related("role")
    if besides is not None:
        held = held.exclude(pk=besides.pk)
    found = conflicts_of(new, [as_grant(r) for r in held], conflict_rules(group_id))
    blocking = [c for c in found if c.severity == ConflictSeverity.BLOCK]
    if blocking:
        raise RoleConflictFound(
            details={"role": [f"{c.other(new.role)} and {new.role}: {c.reason}" for c in blocking]}
        )
    return found


@transaction.atomic
def grant_role(group_id: UUID, wanted: RoleGrant) -> GrantResult:
    """Give a role at once, for the owner command and the demo. In the ERP use :func:`give_role`."""
    result = _store_grant(group_id, wanted, GrantStatus.ACTIVE)
    approvals.refresh_approvers(roles=[result.grant.role.code])
    return result


@transaction.atomic
def give_role(group_id: UUID, wanted: RoleGrant) -> GrantResult:
    """Give a role, or ask Management first when the role needs it (design §8.2).

    Until the approval the role gives nothing. The caller checks who may give roles.
    """
    role = _active_role(group_id, wanted.role_code)
    if not role.needs_approval:
        return grant_role(group_id, wanted)
    result = _store_grant(group_id, wanted, GrantStatus.PENDING_APPROVAL)
    grant = result.grant
    grant.approval_request_id = ask_for_approval(grant).pk
    grant.save(update_fields=["approval_request_id"])
    return result


@transaction.atomic
def activate_grant(grant_id: UUID) -> UserRole:
    """Management approved the role: it counts from today, or from the later day it was asked for."""
    group_id = UserRole.objects.values_list("group_id", flat=True).get(pk=grant_id)
    lock_group(group_id)
    row = UserRole.objects.select_for_update().get(pk=grant_id)
    if row.status != GrantStatus.PENDING_APPROVAL.value:
        raise InvalidStateTransition("This request for a role was ended in the meantime. Reject it.")
    if not row.user.is_active:
        raise BusinessRuleViolation("The person's account is disabled. Reject the request.")
    today = timezone.localdate()
    if row.valid_to is not None and row.valid_to < today:
        raise BusinessRuleViolation("The period asked for is over. Reject the request.")
    row.valid_from = max(row.valid_from, today)  # the past must show that it did not count yet
    _refuse_conflicts(as_grant(row), row.user_id, group_id, besides=row)
    row.status = GrantStatus.ACTIVE.value
    row.save()
    approvals.refresh_approvers(roles=[row.role.code])
    return row


def close_request(grant_id: UUID, *, withdrawn: bool) -> None:
    """The request for the role was rejected, returned or withdrawn."""
    row = UserRole.objects.select_for_update().get(pk=grant_id)
    if row.status != GrantStatus.PENDING_APPROVAL.value:
        return
    if withdrawn:
        _end(row, "Request withdrawn")
    else:
        row.status = GrantStatus.REJECTED.value
        row.save()


def _active_role(group_id: UUID, code: str) -> Role:
    role = Role.objects.filter(group_id=group_id, code=code, is_active=True).first()
    if role is None:
        raise ValidationFailed(details={"role": [f"There is no active role {code}."]})
    return role


def _store_grant(group_id: UUID, wanted: RoleGrant, status: GrantStatus) -> GrantResult:
    reason = clean_reason(wanted.reason)
    lock_group(group_id)
    user = _person(wanted.user_id, group_id)
    role = _active_role(group_id, wanted.role_code)
    if not user.is_active:
        raise BusinessRuleViolation("The account is disabled. Enable it before giving a role.")
    if user.is_service_account and role.needs_approval:
        raise ServiceAccountRole()

    today = timezone.localdate()
    since = wanted.valid_from or today
    if wanted.valid_to is not None and wanted.valid_to < max(since, today):
        raise ValidationFailed(details={"valid_to": ["The end is before the start or in the past."]})
    if wanted.company_id is not None and wanted.company_id not in companies_of(user, today):
        raise ValidationFailed(details={"company": ["The person has no access to this company yet."]})

    new = Grant(role.code, wanted.company_id, Period(since, wanted.valid_to))
    found = _refuse_conflicts(new, user.pk, group_id)
    try:
        with transaction.atomic():
            row = UserRole.objects.create(
                group_id=group_id,
                user=user,
                role=role,
                company_id=wanted.company_id,
                scope_type=wanted.scope_type.value if wanted.scope_type else None,
                valid_from=since,
                valid_to=wanted.valid_to,
                status=status.value,
                reason=reason,
            )
    except IntegrityError as exc:
        if "user_role_no_overlap" in str(exc):
            raise GrantOverlaps() from exc
        raise
    return GrantResult(row, tuple(found))


@transaction.atomic
def revoke_role(group_id: UUID, grant_id: UUID, reason: str) -> UserRole:
    """End a role now. The last lasting System Administrator cannot be ended."""
    text = clean_reason(reason)
    # Before the group's lock: a decision on the request takes the two locks in this order.
    approvals.cancel_for_subject(SUBJECT_TYPE, grant_id, reason=text)
    lock_group(group_id)
    row = UserRole.objects.select_for_update().filter(pk=grant_id, group_id=group_id).first()
    if row is None:
        raise NotFound("Role assignment not found.")
    _person(row.user_id, group_id)
    if row.status not in LIVE:
        raise InvalidStateTransition("This role has already ended.")
    if row.role.code == SYSTEM_ADMIN and row.status == GrantStatus.ACTIVE.value:
        today = timezone.localdate()
        others = grants_in_force(group_id, SYSTEM_ADMIN).exclude(pk=row.pk)
        if is_lasting_administrator(as_grant(row), today) and not any(
            is_lasting_administrator(as_grant(o), today) for o in others
        ):
            raise LastAdministrator()
    was_active = row.status == GrantStatus.ACTIVE.value
    _end(row, text)
    if was_active:
        approvals.refresh_approvers(roles=[row.role.code])
    return row


def _end(row: UserRole, reason: str) -> None:
    ctx = current_context()
    row.status = GrantStatus.REVOKED.value
    row.revoked_at = timezone.now()
    row.revoked_by_id = ctx.user_id if ctx else None
    row.revoke_reason = reason
    row.save()
