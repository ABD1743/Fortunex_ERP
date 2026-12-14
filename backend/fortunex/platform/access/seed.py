"""Copy the permission catalogue to the database and create the standard roles and teams.

Both are safe to repeat on every deployment. A role's permissions are filled in once, when the role
or the permission first appears; after that they belong to the administrators.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from fortunex.platform.access.domain.standard import CONFLICTS, FULL_ACCESS, ROLES, TEAMS
from fortunex.platform.access.models import BusinessTeam, Permission, Role, RoleConflict, RolePermission
from fortunex.shared_kernel.application.permissions import PermissionDef, declared_permissions


@dataclass(frozen=True, slots=True)
class SyncResult:
    added: tuple[str, ...] = ()
    changed: tuple[str, ...] = ()
    retired: tuple[str, ...] = ()
    granted: int = 0


@dataclass(frozen=True, slots=True)
class SeedResult:
    roles: tuple[str, ...] = ()
    conflicts: int = 0
    teams: tuple[str, ...] = ()
    granted: int = 0


def _columns(entry: PermissionDef) -> dict[str, Any]:
    return {
        "module": entry.module,
        "label": entry.label,
        "description": entry.description,
        "kind": entry.kind.value,
        "level": entry.level.value,
        "is_sensitive": entry.is_sensitive,
        "is_active": True,
    }


def _grant_defaults(roles: list[Role], permissions: list[Permission]) -> int:
    catalogue = declared_permissions()
    held = set(
        RolePermission.objects.filter(role__in=roles, permission__in=permissions).values_list(
            "role_id", "permission_id"
        )
    )
    granted = 0
    for permission in permissions:
        entry = catalogue.get(permission.code)
        for role in roles:
            if entry is None or (role.pk, permission.pk) in held:
                continue
            if role.code != FULL_ACCESS and role.code not in entry.default_roles:
                continue
            RolePermission.objects.create(group_id=role.group_id, role=role, permission=permission)
            granted += 1
    return granted


def sync_permissions() -> SyncResult:
    """Make ``adm.permission`` equal to the catalogue declared in code. Call in a transaction."""
    stored = {p.code: p for p in Permission.objects.select_for_update()}
    catalogue = declared_permissions()
    added: list[Permission] = []
    changed: list[str] = []
    for code in sorted(catalogue):
        wanted = _columns(catalogue[code])
        row = stored.get(code)
        if row is None:
            added.append(Permission.objects.create(code=code, **wanted))
        elif any(getattr(row, name) != value for name, value in wanted.items()):
            for name, value in wanted.items():
                setattr(row, name, value)
            row.save()
            changed.append(code)
    retired = [p for code, p in stored.items() if code not in catalogue and p.is_active]
    for row in retired:
        row.is_active = False
        row.save()
    granted = _grant_defaults(list(Role.objects.filter(is_system=True)), added) if added else 0
    return SyncResult(
        tuple(p.code for p in added), tuple(changed), tuple(sorted(p.code for p in retired)), granted
    )


def seed_standard_access(group_id: UUID) -> SeedResult:
    """Create the missing standard roles, conflict rules and teams. Call in a transaction."""
    roles = {r.code: r for r in Role.objects.filter(group_id=group_id)}
    new_roles: list[Role] = []
    for spec in ROLES:
        if spec.code not in roles:
            roles[spec.code] = Role.objects.create(
                group_id=group_id,
                code=spec.code,
                name=spec.name,
                description=spec.description,
                is_system=True,
                default_scope=spec.default_scope.value,
                needs_approval=spec.needs_approval,
            )
            new_roles.append(roles[spec.code])
    granted = _grant_defaults(new_roles, list(Permission.objects.filter(is_active=True))) if new_roles else 0

    pairs = set(RoleConflict.objects.filter(group_id=group_id).values_list("role_a_id", "role_b_id"))
    conflicts = 0
    for rule in CONFLICTS:
        first, second = sorted((roles[rule.role_a].pk, roles[rule.role_b].pk))
        if (first, second) in pairs:
            continue
        RoleConflict.objects.create(
            group_id=group_id,
            role_a_id=first,
            role_b_id=second,
            severity=rule.severity.value,
            reason=rule.reason,
        )
        conflicts += 1

    have = set(BusinessTeam.objects.filter(group_id=group_id).values_list("code", flat=True))
    new_teams = [t for t in TEAMS if t.code not in have]
    for team in new_teams:
        BusinessTeam.objects.create(
            group_id=group_id, code=team.code, name=team.name, product_focus=team.product_focus
        )
    return SeedResult(tuple(r.code for r in new_roles), conflicts, tuple(t.code for t in new_teams), granted)
