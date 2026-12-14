"""Ports the approval engine depends on but does not implement."""

from __future__ import annotations

from collections.abc import Mapping, Set
from functools import lru_cache
from typing import Any, Protocol
from uuid import UUID

from django.conf import settings
from django.utils.module_loading import import_string

from fortunex.platform.approvals.domain.rules import ApproverScope


class ApproverDirectory(Protocol):
    """Finds the users holding any of ``roles`` within ``scope``.

    Implemented by the Role & Data Scope module. ``attributes`` are the request attributes; for
    ``BUSINESS_TEAM`` scope the directory reads ``attributes["business_team_id"]``. The engine
    itself removes inactive users, users without access to the company and the requester, so an
    implementation only answers "who holds this role here".
    """

    def users_with_roles(
        self,
        *,
        group_id: UUID,
        company_id: UUID,
        roles: tuple[str, ...],
        scope: ApproverScope,
        attributes: Mapping[str, Any],
    ) -> Set[UUID]: ...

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
        """Who stands in today, and for which of ``approvers``: ``{stand-in: approver}``.

        ``roles`` is empty for a step that names a person instead of a role.
        """


@lru_cache(maxsize=1)
def _load(path: str) -> ApproverDirectory | None:
    if not path:
        return None
    factory = import_string(path)
    directory: ApproverDirectory = factory() if isinstance(factory, type) else factory
    return directory


def get_approver_directory() -> ApproverDirectory | None:
    return _load(settings.FORTUNEX.get("APPROVER_DIRECTORY", ""))


def reset_approver_directory_cache() -> None:
    _load.cache_clear()
