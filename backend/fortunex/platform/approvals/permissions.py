"""Permissions of the approval engine. Who approves is not a permission: policies name the roles."""

from fortunex.shared_kernel.application.permissions import PermissionKind, PermissionLevel, declare

VIEW_ALL = declare(
    "approvals.view_all",
    "See every approval request",
    "Without it a person sees the requests they sent or decide on.",
    kind=PermissionKind.VIEW,
    default_roles=("MANAGEMENT", "INTERNAL_AUDIT"),
)
MANAGE_POLICIES = declare(
    "approvals.manage_policies",
    "Change approval policies",
    kind=PermissionKind.ADMIN,
    level=PermissionLevel.GROUP,
    default_roles=("SYSTEM_ADMIN",),
)
