"""Real roles for tests: the suites run with the ERP's own permission checker."""

from __future__ import annotations

from itertools import count

from fortunex.platform.access.models import (
    BusinessTeam,
    BusinessTeamMember,
    Permission,
    Role,
    RolePermission,
    UserRole,
)
from fortunex.platform.identity.models import User
from fortunex.shared_kernel.application.permissions import declared_permissions

_number = count(1)

OFFICE = ("documents.view", "documents.upload")
DRAFTS = ("ai.view_drafts", "ai.run_extraction", "ai.review_buyer_po", "ai.review_sales_order_excel")


def allow(user: User, *codes: str, scope: str = "ALL", company=None) -> UserRole:
    """Give the person a role of their own with exactly these permissions."""
    n = next(_number)
    role = Role.objects.create(
        group_id=user.group_id, code=f"TEST_{n}", name=f"Test role {n}", default_scope=scope
    )
    catalogue = declared_permissions()
    for code in codes:
        entry = catalogue[code]
        permission, _ = Permission.objects.get_or_create(
            code=code,
            defaults={
                "module": entry.module,
                "label": entry.label,
                "kind": entry.kind.value,
                "level": entry.level.value,
            },
        )
        RolePermission.objects.create(group_id=user.group_id, role=role, permission=permission)
    return UserRole.objects.create(
        group_id=user.group_id, user=user, role=role, company=company, status="ACTIVE", reason="Test"
    )


def team(group, code: str, *members: User) -> BusinessTeam:
    row, _ = BusinessTeam.objects.get_or_create(
        group=group, code=code, defaults={"name": f"Team {code.title()}"}
    )
    for user in members:
        BusinessTeamMember.objects.create(group=group, business_team=row, user=user, team_role="MERCHANT")
    return row
