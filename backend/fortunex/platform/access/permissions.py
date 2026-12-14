"""Permissions of the access module. More follow with the administration screens (step 4)."""

from fortunex.shared_kernel.application.permissions import PermissionKind, PermissionLevel, declare

MANAGE_DELEGATIONS = declare(
    "access.manage_delegations",
    "Arrange stand-ins for approvers",
    "Name someone who decides approvals for a person who is away. Everyone may do it for themself.",
    kind=PermissionKind.ADMIN,
    level=PermissionLevel.GROUP,
    default_roles=("SYSTEM_ADMIN", "HR"),
)
