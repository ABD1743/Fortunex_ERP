"""Permissions of the notification framework."""

from fortunex.shared_kernel.application.permissions import PermissionKind, PermissionLevel, declare

VIEW_DELIVERIES = declare(
    "notifications.view_deliveries",
    "See the e-mail delivery log",
    kind=PermissionKind.ADMIN,
    level=PermissionLevel.GROUP,
    default_roles=("SYSTEM_ADMIN",),
)
