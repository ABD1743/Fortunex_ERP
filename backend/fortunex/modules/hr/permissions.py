"""Permissions of the HR module."""

from fortunex.shared_kernel.application.permissions import PermissionKind, PermissionLevel, declare

VIEW_EMPLOYEES = declare(
    "hr.view_employees",
    "See the employee register",
    "Name, employee ID, position, department, work e-mail and whether the person can sign in.",
    kind=PermissionKind.VIEW,
    level=PermissionLevel.GROUP,
    default_roles=("HR", "SYSTEM_ADMIN", "MANAGEMENT"),
)
ISSUE_PASSWORDS = declare(
    "hr.issue_passwords",
    "Give a person a new first password",
    "For a new colleague or a forgotten password. The person chooses their own with it.",
    kind=PermissionKind.ADMIN,
    level=PermissionLevel.GROUP,
    default_roles=("SYSTEM_ADMIN",),
)
