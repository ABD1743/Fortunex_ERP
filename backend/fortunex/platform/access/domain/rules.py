"""Rules of roles and data scope, without Django (design: docs/modules/role-and-data-scope.md)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from uuid import UUID

ROLE_CODE_SQL = r"^[A-Z][A-Z0-9_]{1,29}$"
TEAM_CODE_SQL = r"^[A-Z][A-Z0-9_]{1,29}$"
MAX_DELEGATION_DAYS = 60
MIN_REASON = 5
MAX_REASON = 300


class ScopeType(StrEnum):
    """On whose records a role's permissions count."""

    ALL = "ALL"
    BUSINESS_TEAM = "BUSINESS_TEAM"
    OWN_RECORDS = "OWN_RECORDS"
    NONE = "NONE"


class GrantStatus(StrEnum):
    PENDING_APPROVAL = "PENDING_APPROVAL"
    ACTIVE = "ACTIVE"
    REJECTED = "REJECTED"
    REVOKED = "REVOKED"


LIVE_STATUSES = frozenset({GrantStatus.PENDING_APPROVAL, GrantStatus.ACTIVE})


class ConflictSeverity(StrEnum):
    BLOCK = "BLOCK"
    WARN = "WARN"


class ExtraScopeType(StrEnum):
    BUSINESS_TEAM = "BUSINESS_TEAM"
    CUSTOMER = "CUSTOMER"


class ExtraScopeAccess(StrEnum):
    VIEW = "VIEW"
    WORK = "WORK"


class TeamRole(StrEnum):
    """A person's place in the team. Describes; never grants."""

    HEAD = "HEAD"
    MANAGER = "MANAGER"
    MERCHANT = "MERCHANT"
    PD = "PD"
    PRODUCTION = "PRODUCTION"
    DATA_ENTRY = "DATA_ENTRY"
    TECHNICAL = "TECHNICAL"


@dataclass(frozen=True, slots=True)
class Period:
    """Inclusive dates; ``until`` None means open-ended."""

    since: date
    until: date | None = None

    def contains(self, day: date) -> bool:
        return self.since <= day and (self.until is None or day <= self.until)

    def overlaps(self, other: Period) -> bool:
        return (self.until is None or other.since <= self.until) and (
            other.until is None or self.since <= other.until
        )


@dataclass(frozen=True, slots=True)
class Grant:
    """One role held, or asked for, by one person. ``company_id`` None means every company."""

    role: str
    company_id: UUID | None
    period: Period

    def meets(self, other: Grant) -> bool:
        """Both count in at least one company on at least one day."""
        same_company = (
            self.company_id is None or other.company_id is None or self.company_id == other.company_id
        )
        return same_company and self.period.overlaps(other.period)


@dataclass(frozen=True, slots=True)
class Conflict:
    """Two roles that one person must not (``BLOCK``) or should not (``WARN``) hold together."""

    role_a: str
    role_b: str
    severity: ConflictSeverity
    reason: str

    def other(self, role: str) -> str | None:
        if role == self.role_a:
            return self.role_b
        return self.role_a if role == self.role_b else None


def conflicts_of(wanted: Grant, held: Iterable[Grant], rules: Iterable[Conflict]) -> list[Conflict]:
    """Separation-of-duties rules the wanted grant would break, blocking ones first."""
    meeting = {g.role for g in held if g.meets(wanted)}
    found = [r for r in rules if r.other(wanted.role) in meeting]
    return sorted(found, key=lambda r: (r.severity != ConflictSeverity.BLOCK, r.role_a, r.role_b))


def is_lasting_administrator(grant: Grant, today: date) -> bool:
    """An administrator the group can rely on: every company, in force today, no planned end."""
    return grant.company_id is None and grant.period.until is None and grant.period.contains(today)
