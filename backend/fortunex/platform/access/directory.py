"""Business teams for the rest of the ERP, with the buyers they serve.

Which team serves which buyer is master data (``core.business_team_customer``). The access module
may not depend on a business module, so the masters module installs a ``CustomerSource``.
"""

from __future__ import annotations

from collections.abc import Set
from typing import Protocol
from uuid import UUID

from django.db.models import Q, QuerySet
from django.utils import timezone

from fortunex.platform.access.models import BusinessTeam, BusinessTeamMember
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
