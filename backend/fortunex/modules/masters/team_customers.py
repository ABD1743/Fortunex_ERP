"""Which team serves which buyer, for the access module (its ``CustomerSource`` port)."""

from __future__ import annotations

from collections.abc import Set
from uuid import UUID

from django.db.models import Q

from fortunex.modules.masters.models import BusinessTeamCustomer, Party
from fortunex.platform.access.public import set_customer_source


def _rows(company_id: UUID):
    return BusinessTeamCustomer.objects.filter(Q(company__isnull=True) | Q(company_id=company_id))


class TeamCustomers:
    def teams_serving(self, party_id: UUID, *, company_id: UUID) -> Set[UUID]:
        return set(_rows(company_id).filter(party_id=party_id).values_list("business_team_id", flat=True))

    def customers_of(self, team_ids: Set[UUID], *, company_id: UUID) -> Set[UUID]:
        return set(_rows(company_id).filter(business_team_id__in=team_ids).values_list("party_id", flat=True))

    def same_party(self, party_ids: Set[UUID]) -> Set[UUID]:
        """Follow merges both ways: older records name the duplicate, newer ones the party it was
        merged into."""
        known, fresh = set(party_ids), set(party_ids)
        while fresh:
            found: set[UUID] = set()
            for pk, into in Party.objects.filter(
                Q(merged_into_id__in=fresh) | Q(pk__in=fresh, merged_into__isnull=False)
            ).values_list("pk", "merged_into_id"):
                found |= {pk, into}
            fresh = found - known
            known |= fresh
        return known


def install() -> None:
    set_customer_source(TeamCustomers())
