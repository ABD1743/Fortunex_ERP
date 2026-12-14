"""Business teams for the rest of the ERP, with the buyers they serve, and the approvers by role.

Which team serves which buyer is master data (``core.business_team_customer``). The access module
may not depend on a business module, so the masters module installs a ``CustomerSource``.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Set
from typing import Any, Protocol
from uuid import UUID

from django.db.models import Q, QuerySet
from django.utils import timezone

from fortunex.platform.access.domain.rules import ConflictSeverity, Grant, Period, conflicts_of
from fortunex.platform.access.models import BusinessTeam, BusinessTeamMember, Delegation
from fortunex.platform.access.selectors import active_grants, as_grant, conflict_rules
from fortunex.platform.approvals.domain.rules import ApproverScope
from fortunex.shared_kernel.application.context import RequestContext
from fortunex.shared_kernel.application.teams import TeamRef


class CustomerSource(Protocol):
    def teams_serving(self, party_id: UUID, *, company_id: UUID) -> Set[UUID]: ...

    def customers_of(self, team_ids: Set[UUID], *, company_id: UUID) -> Set[UUID]: ...

    def same_party(self, party_ids: Set[UUID]) -> Set[UUID]:
        """The parties and everything merged with them: a merge must not change who sees what."""


class NoCustomers:
    def teams_serving(self, party_id: UUID, *, company_id: UUID) -> Set[UUID]:
        return frozenset()

    def customers_of(self, team_ids: Set[UUID], *, company_id: UUID) -> Set[UUID]:
        return frozenset()

    def same_party(self, party_ids: Set[UUID]) -> Set[UUID]:
        return party_ids


_source: CustomerSource = NoCustomers()


def set_customer_source(source: CustomerSource) -> None:
    global _source
    _source = source


def customer_source() -> CustomerSource:
    return _source


def _refs(rows: QuerySet[BusinessTeam]) -> tuple[TeamRef, ...]:
    return tuple(TeamRef(t.pk, t.code, t.name) for t in rows)


def memberships_today(user_id: UUID, group_id: UUID) -> QuerySet[BusinessTeamMember]:
    today = timezone.localdate()
    return BusinessTeamMember.objects.filter(
        Q(valid_to__isnull=True) | Q(valid_to__gte=today),
        group_id=group_id,
        user_id=user_id,
        valid_from__lte=today,
    )


class AccessApproverDirectory:
    """Who approves: the port of the approval engine (design §9).

    The engine itself leaves out the requester, inactive people and those without the company.
    """

    def users_with_roles(
        self,
        *,
        group_id: UUID,
        company_id: UUID,
        roles: tuple[str, ...],
        scope: ApproverScope,
        attributes: Mapping[str, Any],
    ) -> Set[UUID]:
        grants = active_grants(group_id).filter(role__code__in=roles)
        if scope != ApproverScope.GROUP:
            grants = grants.filter(Q(company_id__isnull=True) | Q(company_id=company_id))
        holders = set(grants.values_list("user_id", flat=True))
        if scope != ApproverScope.BUSINESS_TEAM or not holders:
            return holders
        team_id = _team_of(attributes)
        if team_id is None:
            return frozenset()  # nobody is guessed: an order without a team has no Business Head
        today = timezone.localdate()
        members = BusinessTeamMember.objects.filter(
            Q(valid_to__isnull=True) | Q(valid_to__gte=today),
            group_id=group_id,
            business_team_id=team_id,
            user_id__in=holders,
            valid_from__lte=today,
        )
        return set(members.values_list("user_id", flat=True))

    def stand_ins(
        self,
        *,
        group_id: UUID,
        company_id: UUID,
        approvers: Set[UUID],
        roles: tuple[str, ...],
        scope: ApproverScope,
        attributes: Mapping[str, Any],
    ) -> Mapping[UUID, UUID]:
        today = timezone.localdate()
        rows = list(
            Delegation.objects.filter(
                Q(company_id__isnull=True) | Q(company_id=company_id),
                group_id=group_id,
                delegator_id__in=approvers,
                revoked_at__isnull=True,
                starts_on__lte=today,
                ends_on__gte=today,
            )
            .select_related("role")
            .order_by("created_at")
        )
        if not rows:
            return {}
        # The approver's right must come from the role that was handed over.
        holders = {
            role: self.users_with_roles(
                group_id=group_id, company_id=company_id, roles=(role,), scope=scope, attributes=attributes
            )
            for role in roles
        }
        rules = conflict_rules(group_id)
        held: dict[UUID, list[Grant]] = defaultdict(list)
        for grant in active_grants(group_id).filter(user_id__in={r.delegate_id for r in rows}):
            held[grant.user_id].append(as_grant(grant))
        found: dict[UUID, UUID] = {}
        for row in rows:
            handed_over = [
                role
                for role in roles
                if row.delegator_id in holders[role] and (row.role is None or row.role.code == role)
            ]
            if (roles and not handed_over) or (not roles and row.role is not None):
                continue
            period = Period(row.starts_on, row.ends_on)
            # A role received after the handover may forbid what was allowed on that day.
            if any(
                c.severity == ConflictSeverity.BLOCK
                for role in handed_over
                for c in conflicts_of(Grant(role, company_id, period), held[row.delegate_id], rules)
            ):
                continue
            found.setdefault(row.delegate_id, row.delegator_id)
        return found


def _team_of(attributes: Mapping[str, Any]) -> UUID | None:
    try:
        return UUID(str(attributes.get("business_team_id")))
    except ValueError:
        return None


class BusinessTeamDirectory:
    def find(self, team_id: UUID, *, group_id: UUID) -> TeamRef | None:
        found = _refs(BusinessTeam.objects.filter(pk=team_id, group_id=group_id, is_active=True))
        return found[0] if found else None

    def teams_of(self, ctx: RequestContext) -> tuple[TeamRef, ...]:
        if ctx.user_id is None or ctx.group_id is None:
            return ()
        mine = memberships_today(ctx.user_id, ctx.group_id).values("business_team_id")
        return _refs(BusinessTeam.objects.filter(pk__in=mine, is_active=True).order_by("name"))

    def serving(self, customer_id: UUID, *, group_id: UUID, company_id: UUID) -> Set[UUID]:
        teams = _source.teams_serving(customer_id, company_id=company_id)
        if not teams:
            return frozenset()
        return set(
            BusinessTeam.objects.filter(pk__in=teams, group_id=group_id, is_active=True).values_list(
                "pk", flat=True
            )
        )

    def customers_of(self, team_ids: Set[UUID], *, company_id: UUID) -> Set[UUID]:
        if not team_ids:
            return frozenset()
        return _source.same_party(_source.customers_of(team_ids, company_id=company_id))
