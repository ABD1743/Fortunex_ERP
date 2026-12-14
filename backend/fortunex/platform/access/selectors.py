"""Questions about who holds what. Nothing here changes anything."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from uuid import UUID

from django.db.models import Q, QuerySet
from django.utils import timezone

from fortunex.platform.access.domain.rules import Conflict, ConflictSeverity, Grant, GrantStatus, Period
from fortunex.platform.access.models import RoleConflict, UserRole
from fortunex.platform.approvals.selectors import people_named_as_approver, roles_that_approve
from fortunex.platform.identity.models import User, UserCompanyAccess


def as_grant(row: UserRole) -> Grant:
    return Grant(row.role.code, row.company_id, Period(row.valid_from, row.valid_to))


def conflict_rules(group_id: UUID) -> list[Conflict]:
    rows = RoleConflict.objects.filter(group_id=group_id).select_related("role_a", "role_b")
    return [Conflict(r.role_a.code, r.role_b.code, ConflictSeverity(r.severity), r.reason) for r in rows]


def active_grants(group_id: UUID, day: date | None = None) -> QuerySet[UserRole]:
    """Every role that counts on ``day``."""
    today = day or timezone.localdate()
    return UserRole.objects.filter(
        Q(valid_to__isnull=True) | Q(valid_to__gte=today),
        group_id=group_id,
        role__is_active=True,
        status=GrantStatus.ACTIVE.value,
        valid_from__lte=today,
    ).select_related("role", "user")


def grants_in_force(group_id: UUID, role_code: str, day: date | None = None) -> QuerySet[UserRole]:
    """Grants of the role that count on ``day`` and belong to people who can sign in."""
    return active_grants(group_id, day).filter(
        role__code=role_code, user__is_active=True, user__is_service_account=False
    )


def companies_of(user: User, day: date | None = None) -> set[UUID]:
    """The companies the person may enter on ``day`` or, when access starts later, will enter."""
    access = UserCompanyAccess.objects.filter(
        user=user, company__group_id=user.group_id, company__is_active=True
    ).exclude(valid_to__lt=day or timezone.localdate())
    return set(access.values_list("company_id", flat=True))


def approver_grants(group_id: UUID, user_ids: Iterable[UUID] | None = None) -> list[UserRole]:
    """Roles held today that some approval policy names."""
    rows = active_grants(group_id).filter(role__code__in=roles_that_approve(group_id))
    if user_ids is not None:
        rows = rows.filter(user_id__in=user_ids)
    return list(rows.order_by("role__name"))


def is_approver(user: User) -> bool:
    return bool(approver_grants(user.group_id, [user.pk])) or user.pk in people_named_as_approver(
        user.group_id
    )


def approvers(group_id: UUID) -> QuerySet[User]:
    ids = {g.user_id for g in approver_grants(group_id)} | people_named_as_approver(group_id)
    return User.objects.filter(
        pk__in=ids, group_id=group_id, is_active=True, is_service_account=False
    ).order_by("display_name")
