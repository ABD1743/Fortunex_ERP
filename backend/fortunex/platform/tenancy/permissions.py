"""Permissions of companies, offices and the business calendar."""

from fortunex.shared_kernel.application.permissions import PermissionKind, PermissionLevel, declare

MANAGE_CALENDAR = declare(
    "tenancy.manage_calendar",
    "Change holidays",
    kind=PermissionKind.ADMIN,
    level=PermissionLevel.GROUP,
    default_roles=("SYSTEM_ADMIN", "HR"),
)
