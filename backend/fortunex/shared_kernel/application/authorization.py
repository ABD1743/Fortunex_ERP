"""Permission checks, independent of how permissions are stored.

Code asks ``has_permission(ctx, "approvals.manage_policies")``; the Role & Data Scope module
installs the real checker (roles → permissions, per company) when it loads. Until a checker is
installed every check is **denied**: a missing authorization component must never open access.

Permission codes are ``<module>.<action>`` in lower case.
"""

from __future__ import annotations

import re
from typing import Protocol
from uuid import UUID

from fortunex.shared_kernel.application.context import RequestContext

PERMISSION_PATTERN = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")


class PermissionChecker(Protocol):
    def has_permission(
        self, ctx: RequestContext, permission: str, *, company_id: UUID | None = None
    ) -> bool: ...


class DenyAllChecker:
    """Default until the Role & Data Scope module registers its checker."""

    def has_permission(self, ctx: RequestContext, permission: str, *, company_id: UUID | None = None) -> bool:
        return False


_checker: PermissionChecker = DenyAllChecker()


def set_permission_checker(checker: PermissionChecker) -> None:
    global _checker
    _checker = checker


def get_permission_checker() -> PermissionChecker:
    return _checker


def has_permission(ctx: RequestContext | None, permission: str, *, company_id: UUID | None = None) -> bool:
    if not PERMISSION_PATTERN.match(permission):
        raise ValueError(f"Invalid permission code: {permission!r}")
    if ctx is None or not ctx.is_authenticated:
        return False
    return _checker.has_permission(ctx, permission, company_id=company_id)
