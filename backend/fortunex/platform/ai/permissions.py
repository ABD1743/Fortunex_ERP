"""Permissions of AI Platform Core."""

from fortunex.shared_kernel.application.permissions import PermissionKind, declare

REVIEW_DRAFTS = declare(
    "ai.review_drafts",
    "Review AI drafts",
    "Correct, check again, send for approval or reject what AI read from a document.",
    default_roles=("BUSINESS_HEAD", "MERCH_MANAGER", "MERCHANT", "DATA_ENTRY"),
)
RUN_EXTRACTION = declare(
    "ai.run_extraction",
    "Have a document read by AI again",
    default_roles=(
        "BUSINESS_HEAD",
        "MERCH_MANAGER",
        "MERCHANT",
        "DATA_ENTRY",
        "COMMERCIAL_HEAD",
        "COMMERCIAL_EXEC",
    ),
)
MANAGE_AUTOMATION = declare(
    "ai.manage_automation",
    "Set AI automation and budget",
    "Automation level and confidence limits per document type, monthly budget and the off switch.",
    kind=PermissionKind.ADMIN,
    default_roles=("MANAGEMENT",),
)
