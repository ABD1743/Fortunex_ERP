"""Permissions of the business rules engine."""

from fortunex.shared_kernel.application.permissions import PermissionKind, declare

MANAGE_SETTINGS = declare(
    "rules.manage_settings",
    "Change business rule settings",
    kind=PermissionKind.ADMIN,
    default_roles=("MANAGEMENT",),
)
