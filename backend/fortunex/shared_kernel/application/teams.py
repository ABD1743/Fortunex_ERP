"""Business teams, as the modules that store a team on their records see them.

The access module owns teams and installs the directory; who serves which buyer comes from master
data. Until a directory is installed there are no teams, so no record is ever given to one.
"""

from __future__ import annotations

from collections.abc import Set
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from fortunex.shared_kernel.application.context import RequestContext


@dataclass(frozen=True, slots=True)
class TeamRef:
    id: UUID
    code: str
    name: str


class TeamDirectory(Protocol):
    def find(self, team_id: UUID, *, group_id: UUID) -> TeamRef | None:
        """The team, when it exists in the group and is active."""

    def teams_of(self, ctx: RequestContext) -> tuple[TeamRef, ...]:
        """The active teams the person is a member of today."""

    def serving(self, customer_id: UUID, *, group_id: UUID, company_id: UUID) -> Set[UUID]:
        """The active teams that serve this buyer in this company."""

    def customers_of(self, team_ids: Set[UUID], *, company_id: UUID) -> Set[UUID]:
        """The buyers these teams serve in this company."""


class NoTeams:
    def find(self, team_id: UUID, *, group_id: UUID) -> TeamRef | None:
        return None

    def teams_of(self, ctx: RequestContext) -> tuple[TeamRef, ...]:
        return ()

    def serving(self, customer_id: UUID, *, group_id: UUID, company_id: UUID) -> Set[UUID]:
        return frozenset()

    def customers_of(self, team_ids: Set[UUID], *, company_id: UUID) -> Set[UUID]:
        return frozenset()


_directory: TeamDirectory = NoTeams()


def set_team_directory(directory: TeamDirectory) -> None:
    global _directory
    _directory = directory


def team_directory() -> TeamDirectory:
    return _directory
