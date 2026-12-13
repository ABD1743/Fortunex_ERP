"""Permissions of attachments and document intake."""

from fortunex.shared_kernel.application.permissions import PermissionKind, declare

MANAGE = declare(
    "documents.manage",
    "Manage all documents",
    "Process other people's uploads again, and see every upload and the processing queue.",
    kind=PermissionKind.ADMIN,
    default_roles=("BUSINESS_HEAD", "COMMERCIAL_HEAD"),
)
