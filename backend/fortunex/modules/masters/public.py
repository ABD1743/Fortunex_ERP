"""The only master-data API other modules may use.

Returns frozen values, never models, so callers cannot change masters by accident::

    from fortunex.modules.masters import public as masters

    buyer = masters.require_active_party(order.customer_id, role="CUSTOMER")
    rate = masters.rate_on("BDT", "USD", order_date)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

from fortunex.modules.masters import services
from fortunex.modules.masters.domain.rules import PartyRole, PartyStatus, RateType
from fortunex.modules.masters.models import Party, Season
from fortunex.shared_kernel.domain.errors import NotFound


@dataclass(frozen=True, slots=True)
class PartyRef:
    id: UUID
    code: str
    name: str
    country_code: str
    status: str
    roles: tuple[str, ...]
    default_currency: str | None
    is_related_party: bool


@dataclass(frozen=True, slots=True)
class SeasonRef:
    id: UUID
    code: str
    name: str
    year: int
    buyer_id: UUID | None


def _ref(party: Party) -> PartyRef:
    return PartyRef(
        id=party.pk,
        code=party.code,
        name=party.name,
        country_code=party.country_id,
        status=party.status,
        roles=tuple(services.role_codes(party)),
        default_currency=party.default_currency_id,
        is_related_party=party.is_related_party,
    )


def get_party(party_id: UUID) -> PartyRef:
    return _ref(services.get_party(party_id))


def require_active_party(party_id: UUID, *, role: str | None = None) -> PartyRef:
    """The party, if it may be used on a new document (ACTIVE and, when given, holding ``role``)."""
    ref = get_party(party_id)
    if ref.status != PartyStatus.ACTIVE:
        raise services.PartyNotUsable(f"{ref.code} is {ref.status.lower().replace('_', ' ')}.")
    if role is not None and PartyRole(role).value not in ref.roles:
        raise services.PartyNotUsable(f"{ref.code} is not a {role.lower().replace('_', ' ')}.")
    return ref


def require_season(season_id: UUID) -> SeasonRef:
    season: Season = services.get_season(season_id)
    if not season.is_active:
        raise NotFound(f"Season {season.code} is closed.")
    return SeasonRef(season.pk, season.code, season.name, season.year, season.buyer_id)


def rate_on(
    from_currency: str, to_currency: str, on: date, *, rate_type: str = RateType.SPOT.value
) -> Decimal | None:
    return services.rate_on(from_currency.upper(), to_currency.upper(), on, rate_type=rate_type)
