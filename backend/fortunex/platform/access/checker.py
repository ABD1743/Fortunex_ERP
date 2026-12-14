"""The permission checker of the ERP: roles → permissions → on whose records.

The first check of a request reads the person's roles, permissions, teams and extra scopes (one
indexed query each) and keeps them for that request only. Nothing is kept between requests, so a
role that was ended stops working at the next click, on every server.
"""

from __future__ import annotations

from collections import defaultdict
from uuid import UUID

from django.db.models import Q
from django.utils import timezone

from fortunex.platform.access.directory import customer_source, memberships_today
from fortunex.platform.access.domain.effective import ExtraScope, HeldRole, PersonAccess
from fortunex.platform.access.domain.rules import ExtraScopeAccess, GrantStatus, ScopeType
from fortunex.platform.access.models import DataScope, RolePermission, UserRole
from fortunex.shared_kernel.application.authorization import (
    NO_RECORDS,
    AccessSummary,
    RecordScope,
    RoleRef,
)
from fortunex.shared_kernel.application.context import RequestContext, context_memo
from fortunex.shared_kernel.application.permissions import PermissionLevel, declared_permissions
from fortunex.shared_kernel.application.teams import team_directory

NOBODY = PersonAccess()


def _load(user_id: UUID, group_id: UUID) -> PersonAccess:
    today = timezone.localdate()
    in_force = Q(valid_to__isnull=True) | Q(valid_to__gte=today)
    grants = list(
        UserRole.objects.filter(
            in_force,
            group_id=group_id,
            user_id=user_id,
            user__is_active=True,
            status=GrantStatus.ACTIVE.value,
            valid_from__lte=today,
            role__is_active=True,
        ).select_related("role")
    )
    if not grants:
        return NOBODY
    codes: dict[UUID, set[str]] = defaultdict(set)
    for role_id, code in RolePermission.objects.filter(
        role_id__in={g.role_id for g in grants}, permission__is_active=True
    ).values_list("role_id", "permission__code"):
        codes[role_id].add(code)
    extras = DataScope.objects.filter(
        in_force, group_id=group_id, user_id=user_id, valid_from__lte=today, revoked_at__isnull=True
    )
    return PersonAccess(
        roles=tuple(
            HeldRole(
                g.role.code,
                g.role.name,
                g.company_id,
                ScopeType(g.scope_type or g.role.default_scope),
                frozenset(codes[g.role_id]),
            )
            for g in grants
        ),
        teams=frozenset(memberships_today(user_id, group_id).values_list("business_team_id", flat=True)),
        extras=tuple(
            ExtraScope(
                x.company_id,
                ExtraScopeAccess(x.access),
                x.business_team_id,
                frozenset(customer_source().same_party({x.party_id})) if x.party_id else frozenset(),
            )
            for x in extras
        ),
    )


class AccessChecker:
    def _person(self, ctx: RequestContext) -> PersonAccess:
        if ctx.user_id is None or ctx.group_id is None:
            return NOBODY
        memo = context_memo()
        key = ("access", ctx.group_id, ctx.user_id)
        if memo is None:
            return _load(ctx.user_id, ctx.group_id)
        if key not in memo:
            memo[key] = _load(ctx.user_id, ctx.group_id)
        found: PersonAccess = memo[key]
        return found

    def has_permission(self, ctx: RequestContext, permission: str, *, company_id: UUID | None = None) -> bool:
        entry = declared_permissions().get(permission)
        if entry is None:
            return False
        person = self._person(ctx)
        if entry.level == PermissionLevel.GROUP:
            return person.holds_everywhere(permission)
        if company_id is not None:
            return ctx.can_access_company(company_id) and person.holds(permission, company_id)
        return bool(ctx.company_ids) and all(person.holds(permission, c) for c in ctx.company_ids)

    def record_scope(self, ctx: RequestContext, permission: str, *, company_id: UUID) -> RecordScope:
        entry = declared_permissions().get(permission)
        if entry is None or not ctx.can_access_company(company_id):
            return NO_RECORDS
        return self._person(ctx).records(permission, entry.kind, company_id)

    def summary(self, ctx: RequestContext) -> AccessSummary:
        person, company = self._person(ctx), ctx.active_company_id
        roles = {
            r.code: RoleRef(r.code, r.name)
            for r in person.roles
            if r.company_id is None or (company is not None and r.counts_in(company))
        }
        held = tuple(
            sorted(c for c in declared_permissions() if self.has_permission(ctx, c, company_id=company))
        )
        attention = []
        if not ctx.company_ids:
            attention.append("no_company")
        if not roles:
            attention.append("no_role")
        by_team = any(r.scope == ScopeType.BUSINESS_TEAM for r in person.roles)
        if by_team and not person.teams and not any(x.team_id for x in person.extras):
            attention.append("no_team")
        return AccessSummary(
            tuple(roles[c] for c in sorted(roles)), held, team_directory().teams_of(ctx), tuple(attention)
        )
