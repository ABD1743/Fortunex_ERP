"""What one person may do today: the union of their roles, teams and extra scopes (design §6.1)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from fortunex.platform.access.domain.rules import ExtraScopeAccess, ScopeType
from fortunex.shared_kernel.application.authorization import NO_RECORDS, RecordScope
from fortunex.shared_kernel.application.permissions import PermissionKind


@dataclass(frozen=True, slots=True)
class HeldRole:
    code: str
    name: str
    company_id: UUID | None  # None = every company the person may enter
    scope: ScopeType
    permissions: frozenset[str]

    def counts_in(self, company_id: UUID) -> bool:
        return self.company_id is None or self.company_id == company_id


@dataclass(frozen=True, slots=True)
class ExtraScope:
    company_id: UUID | None
    access: ExtraScopeAccess
    team_id: UUID | None = None
    customers: frozenset[UUID] = frozenset()


@dataclass(frozen=True, slots=True)
class PersonAccess:
    roles: tuple[HeldRole, ...] = ()
    teams: frozenset[UUID] = frozenset()
    extras: tuple[ExtraScope, ...] = ()

    def _with(self, permission: str, company_id: UUID) -> list[HeldRole]:
        return [r for r in self.roles if permission in r.permissions and r.counts_in(company_id)]

    def holds(self, permission: str, company_id: UUID) -> bool:
        return bool(self._with(permission, company_id))

    def holds_everywhere(self, permission: str) -> bool:
        """For data shared by all companies: only a grant for all companies counts."""
        return any(permission in r.permissions and r.company_id is None for r in self.roles)

    def records(self, permission: str, kind: PermissionKind, company_id: UUID) -> RecordScope:
        roles = self._with(permission, company_id)
        if not roles:
            return NO_RECORDS  # extra scopes widen a permission, they never give one
        scopes = {r.scope for r in roles}
        if ScopeType.ALL in scopes:
            return RecordScope(everything=True)
        by_team = ScopeType.BUSINESS_TEAM in scopes
        teams = set(self.teams) if by_team else set()
        customers: set[UUID] = set()
        for extra in self.extras:
            if extra.company_id not in (None, company_id):
                continue
            if kind != PermissionKind.VIEW and extra.access != ExtraScopeAccess.WORK:
                continue
            if extra.team_id is not None:
                teams.add(extra.team_id)
            customers |= extra.customers
        return RecordScope(
            teams=frozenset(teams),
            customers=frozenset(customers),
            own=ScopeType.OWN_RECORDS in scopes,
            own_unassigned=by_team,
        )
