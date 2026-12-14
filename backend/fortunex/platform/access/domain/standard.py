"""Standard roles, separation-of-duties rules and business teams of Fortunex.

Roles and approvers come from the management-approved ERP Entry SOP; teams from the buyer rules
(docs/discovery/01-business-discovery.md §4 and §6). Seeding creates what is missing and never
overwrites what an administrator changed.
"""

from __future__ import annotations

from dataclasses import dataclass

from fortunex.platform.access.domain.rules import Conflict, ConflictSeverity, ScopeType

SYSTEM_ADMIN = "SYSTEM_ADMIN"
MANAGEMENT = "MANAGEMENT"
#: Holds every permission, also those of modules that come later (``seed``).
FULL_ACCESS = "FULL_ACCESS"


@dataclass(frozen=True, slots=True)
class StandardRole:
    code: str
    name: str
    description: str
    default_scope: ScopeType
    needs_approval: bool = False


_ALL, _TEAM, _NONE = ScopeType.ALL, ScopeType.BUSINESS_TEAM, ScopeType.NONE

ROLES = (
    StandardRole(
        MANAGEMENT,
        "Management",
        "Managing Director and Directors. Approves costing, contracts, revisions and payments.",
        _ALL,
        needs_approval=True,
    ),
    StandardRole(
        "BUSINESS_HEAD",
        "Business Head",
        "Leads a business team (also VP Merchandising). Approves its orders, costings and RMPOs.",
        _TEAM,
        needs_approval=True,
    ),
    StandardRole(
        "MERCH_MANAGER",
        "Merchandising Manager",
        "Approves the team's orders, costings and RMPOs with the Business Head.",
        _TEAM,
        needs_approval=True,
    ),
    StandardRole("MERCHANT", "Merchant", "Runs the team's orders, costing, BOM and RMPO.", _TEAM),
    StandardRole("DATA_ENTRY", "Data Entry", "Enters the team's Sale Orders and BOMs.", _TEAM),
    StandardRole(
        "PD_MANAGER", "Product Development", "Styles, samples and development costing of the team.", _TEAM
    ),
    StandardRole(
        "PRODUCTION_MANAGER", "Production", "Factory follow-up and daily production of the team.", _TEAM
    ),
    StandardRole("TECHNICAL", "Technical", "Measurements, FIT and PP of the teams served.", _TEAM),
    StandardRole("QA", "Quality", "Inspections, tests and daily updates from the factory.", _TEAM),
    StandardRole(
        "RL_TEAM",
        "Retail Link team",
        "Walmart quotes and purchase orders. Sees the customers given to each person.",
        _NONE,
    ),
    StandardRole(
        "INTERNAL_AUDIT",
        "Internal Audit",
        "First approval of the BOM; reads everything.",
        _ALL,
        needs_approval=True,
    ),
    StandardRole(
        "COMMERCIAL_HEAD",
        "Commercial Head",
        "Head of Logistics and Commercial. Approves parties and container costing.",
        _ALL,
        needs_approval=True,
    ),
    StandardRole(
        "COMMERCIAL_EXEC", "Commercial Executive", "Contracts, shipments and shipping documents.", _ALL
    ),
    StandardRole(
        "ACCOUNTS_HEAD",
        "Accounts Head",
        "Head of Accounts and Finance. Checks payments before Management approves.",
        _ALL,
        needs_approval=True,
    ),
    StandardRole("ACCOUNTS_EXEC", "Accounts Executive", "Bills, receipts and bookkeeping.", _ALL),
    StandardRole("HR", "HR and Admin", "People, calendar and leave.", _NONE),
    StandardRole(
        SYSTEM_ADMIN,
        "System Administrator",
        "Sets up people, roles and settings. Sees no orders, prices or drafts.",
        _NONE,
        needs_approval=True,
    ),
    StandardRole(
        FULL_ACCESS,
        "Full Access Administrator",
        "Sees and works on everything in every team. Approves nothing in place of the approvers. "
        "For the ERP owner only.",
        _ALL,
        needs_approval=True,
    ),
    StandardRole("VIEWER", "Viewer", "Reads what is given person by person.", _NONE),
)

_BOM = "Would enter or second-approve a BOM they audit."
_POWER = "Could grant access and then use it to approve."
_B, _W = ConflictSeverity.BLOCK, ConflictSeverity.WARN

CONFLICTS = (
    *(
        Conflict("INTERNAL_AUDIT", role, _B, _BOM)
        for role in ("BUSINESS_HEAD", "MERCH_MANAGER", "MERCHANT", "DATA_ENTRY")
    ),
    Conflict("ACCOUNTS_HEAD", MANAGEMENT, _B, "Would check and release the same payment."),
    Conflict("COMMERCIAL_HEAD", MANAGEMENT, _W, "Would approve container costing twice."),
    Conflict("COMMERCIAL_EXEC", "ACCOUNTS_EXEC", _W, "Would issue and book the same invoice."),
    *(
        Conflict(administrator, role.code, _B, _POWER)
        for administrator in (SYSTEM_ADMIN, FULL_ACCESS)
        for role in ROLES
        if role.needs_approval and role.code not in (SYSTEM_ADMIN, FULL_ACCESS)
    ),
)


@dataclass(frozen=True, slots=True)
class StandardTeam:
    code: str
    name: str
    product_focus: str = ""


TEAMS = (
    StandardTeam("VANDANA", "Team Vandana", "Woven, knit"),
    StandardTeam("AMIT", "Team Amit", "Sweater"),
    StandardTeam("RANI", "Team Rani", "Denim, washed woven"),
    StandardTeam("REEMA", "Team Reema", "Woven, knit"),
    StandardTeam("SAIFUR", "Team Saifur", "Woven shirts"),
    StandardTeam("RUPA", "Team Rupa"),
    StandardTeam("ARUN", "Team Arun"),
)
