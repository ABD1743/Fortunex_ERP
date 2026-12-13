"""Give and end roles (design: docs/modules/role-and-data-scope.md §8).

The rules here hold for every caller: the owner command today, the API and the approval handler
later. They run with the group's row locked, so two administrators cannot create a forbidden
combination, or end the last two administrators, at the same moment.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import Q, QuerySet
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
from fortunex.platform.access.models import Role, RoleConflict, UserRole
from fortunex.platform.identity.models import User, UserCompanyAccess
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


def _reason(text: str) -> str:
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


def _as_grant(row: UserRole) -> Grant:
    return Grant(row.role.code, row.company_id, Period(row.valid_from, row.valid_to))


def _conflict_rules(group_id: UUID) -> list[Conflict]:
    rows = RoleConflict.objects.filter(group_id=group_id).select_related("role_a", "role_b")
    return [Conflict(r.role_a.code, r.role_b.code, ConflictSeverity(r.severity), r.reason) for r in rows]


def grants_in_force(group_id: UUID, role_code: str, day: date | None = None) -> QuerySet[UserRole]:
    """Grants of the role that count on ``day`` and belong to people who can sign in."""
    today = day or timezone.localdate()
    return UserRole.objects.filter(
        Q(valid_to__isnull=True) | Q(valid_to__gte=today),
        group_id=group_id,
        role__code=role_code,
        role__is_active=True,
        status=GrantStatus.ACTIVE.value,
        valid_from__lte=today,
        user__is_active=True,
        user__is_service_account=False,
    ).select_related("role", "user")


def _may_enter(user: User, company_id: UUID, today: date) -> bool:
    return (
        UserCompanyAccess.objects.filter(
            user=user, company_id=company_id, company__group_id=user.group_id, company__is_active=True
        )
        .exclude(valid_to__lt=today)
        .exists()
    )


@transaction.atomic
def grant_role(group_id: UUID, wanted: RoleGrant) -> GrantResult:
    """Give a role at once. Whether it needed an approval first is the caller's decision."""
    reason = _reason(wanted.reason)
    lock_group(group_id)
    user = _person(wanted.user_id, group_id)
    role = Role.objects.filter(group_id=group_id, code=wanted.role_code, is_active=True).first()
    if role is None:
        raise ValidationFailed(details={"role": [f"There is no active role {wanted.role_code}."]})
    if not user.is_active:
        raise BusinessRuleViolation("The account is disabled. Enable it before giving a role.")
    if user.is_service_account and role.needs_approval:
        raise ServiceAccountRole()

    today = timezone.localdate()
    since = wanted.valid_from or today
    if wanted.valid_to is not None and wanted.valid_to < max(since, today):
        raise ValidationFailed(details={"valid_to": ["The end is before the start or in the past."]})
    if wanted.company_id is not None and not _may_enter(user, wanted.company_id, today):
        raise ValidationFailed(details={"company": ["The person has no access to this company yet."]})

    new = Grant(role.code, wanted.company_id, Period(since, wanted.valid_to))
    held = UserRole.objects.filter(user=user, status__in=LIVE).select_related("role")
    found = conflicts_of(new, [_as_grant(r) for r in held], _conflict_rules(group_id))
    blocking = [c for c in found if c.severity == ConflictSeverity.BLOCK]
    if blocking:
        raise RoleConflictFound(
            details={"role": [f"{c.other(role.code)} and {role.code}: {c.reason}" for c in blocking]}
        )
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
                status=GrantStatus.ACTIVE.value,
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
    text = _reason(reason)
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
        if is_lasting_administrator(_as_grant(row), today) and not any(
            is_lasting_administrator(_as_grant(o), today) for o in others
        ):
            raise LastAdministrator()
    ctx = current_context()
    row.status = GrantStatus.REVOKED.value
    row.revoked_at = timezone.now()
    row.revoked_by_id = ctx.user_id if ctx else None
    row.revoke_reason = text
    row.save()
    return row
