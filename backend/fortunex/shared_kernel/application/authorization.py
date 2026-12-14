"""Who may do what, and on whose records, independent of how that is stored.

Two questions, one answerer:

* ``has_permission(ctx, EDIT_PARTIES, company_id=…)``: may the person do this in that company?
* ``record_scope(ctx, VIEW_DRAFTS, company_id=…)``: on whose records? Lists and records use it
  through ``scoped()`` (``shared_kernel.infrastructure.scoping``).

The access module installs the real checker (roles → permissions → scope) when it loads. Until a
checker is installed everything is **denied**: a missing authorization component must never open
access.

Permission codes are ``<module>.<action>`` in lower case.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from fortunex.shared_kernel.application.context import RequestContext
from fortunex.shared_kernel.application.teams import TeamRef

PERMISSION_PATTERN = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")


@dataclass(frozen=True, slots=True)
class RecordScope:
    """The records of one company on which one permission counts. Empty by default."""

    everything: bool = False
    teams: frozenset[UUID] = frozenset()
    customers: frozenset[UUID] = frozenset()
    own: bool = False  # what the person created or is responsible for
    own_unassigned: bool = False  # the same, while no team owns it yet

    @property
    def is_empty(self) -> bool:
        return not (self.everything or self.teams or self.customers or self.own or self.own_unassigned)

    def covers_team(self, team_id: UUID) -> bool:
        return self.everything or team_id in self.teams


NO_RECORDS = RecordScope()


@dataclass(frozen=True, slots=True)
class RoleRef:
    code: str
    name: str


@dataclass(frozen=True, slots=True)
class AccessSummary:
    """What the person holds in the active company, for the web app's menus."""

    roles: tuple[RoleRef, ...] = ()
    permissions: tuple[str, ...] = ()
    teams: tuple[TeamRef, ...] = ()
    needs_attention: tuple[str, ...] = ()  # why they may see nothing: no_company, no_role, no_team


class PermissionChecker(Protocol):
    def has_permission(
        self, ctx: RequestContext, permission: str, *, company_id: UUID | None = None
    ) -> bool: ...

    def record_scope(self, ctx: RequestContext, permission: str, *, company_id: UUID) -> RecordScope: ...

    def summary(self, ctx: RequestContext) -> AccessSummary: ...


class DenyAllChecker:
    """Default until the access module registers its checker."""

    def has_permission(self, ctx: RequestContext, permission: str, *, company_id: UUID | None = None) -> bool:
        return False

    def record_scope(self, ctx: RequestContext, permission: str, *, company_id: UUID) -> RecordScope:
        return NO_RECORDS

    def summary(self, ctx: RequestContext) -> AccessSummary:
        return AccessSummary()


_checker: PermissionChecker = DenyAllChecker()


def set_permission_checker(checker: PermissionChecker) -> None:
    global _checker
    _checker = checker


def get_permission_checker() -> PermissionChecker:
    return _checker


def _check_code(permission: str) -> None:
    if not PERMISSION_PATTERN.match(permission):
        raise ValueError(f"Invalid permission code: {permission!r}")


def has_permission(ctx: RequestContext | None, permission: str, *, company_id: UUID | None = None) -> bool:
    """Without a company: in **every** company the person may enter."""
    _check_code(permission)
    if ctx is None or not ctx.is_authenticated:
        return False
    return _checker.has_permission(ctx, permission, company_id=company_id)


def record_scope(ctx: RequestContext | None, permission: str, *, company_id: UUID) -> RecordScope:
    _check_code(permission)
    if ctx is None or not ctx.is_authenticated or not ctx.can_access_company(company_id):
        return NO_RECORDS
    return _checker.record_scope(ctx, permission, company_id=company_id)


def access_summary(ctx: RequestContext | None) -> AccessSummary:
    if ctx is None or not ctx.is_authenticated:
        return AccessSummary()
    return _checker.summary(ctx)
