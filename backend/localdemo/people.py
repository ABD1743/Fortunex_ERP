"""The demo people: who they are, where they work, what they may do (framework-free)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import NAMESPACE_URL, UUID, uuid5

DOMAIN = "demo.fortunex.example"
ALL = "*"


@dataclass(frozen=True, slots=True)
class Person:
    key: str
    name: str
    job_title: str
    companies: tuple[str, ...]  # company codes; the first is the default
    permissions: frozenset[str]
    approval_roles: frozenset[str] = frozenset()

    @property
    def email(self) -> str:
        return f"{self.key}@{DOMAIN}"

    @property
    def object_id(self) -> UUID:
        """What Entra ID calls ``oid``: the same for a person on every PC."""
        return uuid5(NAMESPACE_URL, f"https://{DOMAIN}/{self.key}")


PEOPLE = (
    Person(
        "merchandiser",
        "Demo Merchandiser",
        "Merchandiser",
        ("FX",),
        frozenset({"ai.review_drafts", "ai.run_extraction", "masters.edit_parties", "masters.edit_seasons"}),
    ),
    Person(
        "business.head",
        "Demo Business Head",
        "Business Head",
        ("FX",),
        frozenset({"ai.review_drafts", "ai.run_extraction", "masters.edit_parties", "masters.edit_seasons"}),
        frozenset({"BUSINESS_HEAD", "MERCH_MANAGER"}),
    ),
    Person(
        "commercial.head",
        "Demo Commercial Head",
        "Commercial Head",
        ("FX",),
        frozenset({"documents.manage", "masters.edit_parties", "masters.merge_parties"}),
        frozenset({"COMMERCIAL_HEAD"}),
    ),
    Person(
        "management",
        "Demo Management",
        "Management",
        ("FX", "HL", "RG", "IG", "DTL"),
        frozenset(
            {
                "approvals.view_all",
                "ai.manage_automation",
                "rules.manage_settings",
                "masters.verify_company_banks",
                "masters.view_bank_numbers",
            }
        ),
        frozenset({"MANAGEMENT"}),
    ),
    Person(
        "accounts.head",
        "Demo Accounts Head",
        "Accounts Head",
        ("FX", "HL", "RG", "IG", "DTL"),
        frozenset(
            {
                "masters.manage_currencies",
                "masters.manage_company_banks",
                "masters.verify_company_banks",
                "masters.view_bank_numbers",
            }
        ),
        frozenset({"ACCOUNTS_HEAD"}),
    ),
    Person("it.admin", "Demo IT Administrator", "IT", ("FX", "HL", "RG", "IG", "DTL"), frozenset({ALL})),
    Person(
        "dubai.merchandiser",
        "Demo Dubai Merchandiser",
        "Merchandiser, Dubai company only",
        ("IG",),
        frozenset({"ai.review_drafts", "ai.run_extraction", "masters.edit_parties"}),
    ),
)
BY_EMAIL = {p.email: p for p in PEOPLE}


def may(person: Person | None, permission: str) -> bool:
    return person is not None and (permission in person.permissions or ALL in person.permissions)
