"""Permissions of the master data module."""

from fortunex.shared_kernel.application.permissions import PermissionKind, PermissionLevel, declare

EDIT_PARTIES = declare(
    "masters.edit_parties",
    "Create and change parties",
    "Buyers, brands, factories and suppliers with their addresses, contacts and profiles.",
    default_roles=("BUSINESS_HEAD", "MERCH_MANAGER", "MERCHANT", "COMMERCIAL_HEAD", "COMMERCIAL_EXEC"),
)
MERGE_PARTIES = declare(
    "masters.merge_parties",
    "Merge duplicate parties",
    kind=PermissionKind.ADMIN,
    level=PermissionLevel.GROUP,
    default_roles=("COMMERCIAL_HEAD",),
)
EDIT_SEASONS = declare(
    "masters.edit_seasons",
    "Create and change seasons",
    level=PermissionLevel.GROUP,
    default_roles=("BUSINESS_HEAD", "MERCH_MANAGER"),
)
MANAGE_CURRENCIES = declare(
    "masters.manage_currencies",
    "Switch currencies on and enter exchange rates",
    kind=PermissionKind.ADMIN,
    level=PermissionLevel.GROUP,
    default_roles=("ACCOUNTS_HEAD",),
)
MANAGE_COMPANY_BANKS = declare(
    "masters.manage_company_banks",
    "Enter the companies' bank accounts",
    "New accounts and changes wait until a second person has checked them.",
    kind=PermissionKind.ADMIN,
    is_sensitive=True,
    default_roles=("ACCOUNTS_HEAD", "COMMERCIAL_HEAD"),
)
VERIFY_COMPANY_BANKS = declare(
    "masters.verify_company_banks",
    "Check and release the companies' bank accounts",
    "Never possible for the person who entered the details.",
    kind=PermissionKind.ADMIN,
    is_sensitive=True,
    default_roles=("ACCOUNTS_HEAD", "MANAGEMENT"),
)
VIEW_BANK_NUMBERS = declare(
    "masters.view_bank_numbers",
    "See full bank account numbers",
    "Everyone else sees the last four digits. Each look is recorded.",
    kind=PermissionKind.VIEW,
    is_sensitive=True,
    default_roles=("ACCOUNTS_HEAD", "COMMERCIAL_HEAD", "MANAGEMENT"),
)
