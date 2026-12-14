"""Permissions of AI Platform Core."""

from fortunex.shared_kernel.application.permissions import PermissionKind, declare

VIEW_DRAFTS = declare(
    "ai.view_drafts",
    "See AI drafts",
    "What AI read from the documents of the person's teams or customers.",
    kind=PermissionKind.VIEW,
    default_roles=(
        "MANAGEMENT",
        "BUSINESS_HEAD",
        "MERCH_MANAGER",
        "MERCHANT",
        "DATA_ENTRY",
        "COMMERCIAL_HEAD",
        "COMMERCIAL_EXEC",
        "INTERNAL_AUDIT",
    ),
)
REVIEW_BUYER_PO = declare(
    "ai.review_buyer_po",
    "Review AI drafts of buyer POs",
    "Correct, check again, send for approval or reject what AI read from a buyer's purchase order.",
    default_roles=("BUSINESS_HEAD", "MERCH_MANAGER", "MERCHANT", "DATA_ENTRY"),
)
REVIEW_SALES_ORDER_EXCEL = declare(
    "ai.review_sales_order_excel",
    "Review AI drafts of sales order sheets",
    "Correct, check again, send for approval or reject what AI read from a sales order in Excel.",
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

#: Who reviews what: merchants the buyer POs, Commercial later the factory invoices. A document type
#: gets its permission together with its reader; a type that is not listed can be reviewed by nobody.
REVIEW_PERMISSIONS = {
    "BUYER_PO": REVIEW_BUYER_PO,
    "SALES_ORDER_EXCEL": REVIEW_SALES_ORDER_EXCEL,
}
