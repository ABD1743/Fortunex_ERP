"""Permissions of attachments and document intake."""

from fortunex.shared_kernel.application.permissions import PermissionKind, declare

#: Every standard role except VIEWER, and FULL_ACCESS, which holds every permission anyway.
#: Whose documents they see depends on the role's scope.
EVERY_WORKING_ROLE = (
    "MANAGEMENT",
    "BUSINESS_HEAD",
    "MERCH_MANAGER",
    "MERCHANT",
    "DATA_ENTRY",
    "PD_MANAGER",
    "PRODUCTION_MANAGER",
    "TECHNICAL",
    "QA",
    "RL_TEAM",
    "INTERNAL_AUDIT",
    "COMMERCIAL_HEAD",
    "COMMERCIAL_EXEC",
    "ACCOUNTS_HEAD",
    "ACCOUNTS_EXEC",
    "HR",
    "SYSTEM_ADMIN",
)
VIEW = declare(
    "documents.view",
    "See documents",
    "Documents of the person's teams or customers. Everyone always sees their own uploads.",
    kind=PermissionKind.VIEW,
    default_roles=(*EVERY_WORKING_ROLE, "VIEWER"),
)
UPLOAD = declare(
    "documents.upload",
    "Upload and correct documents",
    "Add files; correct, replace and archive documents of the own team, or own uploads.",
    default_roles=EVERY_WORKING_ROLE,
)
MANAGE = declare(
    "documents.manage",
    "Manage all documents",
    "Process other people's uploads again, see every upload and the processing queue, and take "
    "documents without a team for the own team.",
    kind=PermissionKind.ADMIN,
    default_roles=("BUSINESS_HEAD", "COMMERCIAL_HEAD"),
)
