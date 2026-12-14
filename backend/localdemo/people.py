"""The demo people: who they are, where they work, their role and team (framework-free)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import NAMESPACE_URL, UUID, uuid5

DOMAIN = "demo.fortunex.example"
EVERY_COMPANY = ("FX", "HL", "RG", "IG", "DTL")


@dataclass(frozen=True, slots=True)
class Person:
    key: str
    name: str
    job_title: str
    companies: tuple[str, ...]  # company codes; the first is the default
    role: str  # a standard role of the ERP; what it may do comes from the role, as in production
    team: str | None = None  # code of the business team
    team_role: str = "MERCHANT"

    @property
    def email(self) -> str:
        return f"{self.key}@{DOMAIN}"

    @property
    def object_id(self) -> UUID:
        """What Entra ID calls ``oid``: the same for a person on every PC."""
        return uuid5(NAMESPACE_URL, f"https://{DOMAIN}/{self.key}")


PEOPLE = (
    Person("merchandiser", "Demo Merchandiser", "Merchandiser, Team Rani", ("FX",), "MERCHANT", "RANI"),
    Person(
        "sweater.merchandiser",
        "Demo Sweater Merchandiser",
        "Merchandiser, Team Amit",
        ("FX",),
        "MERCHANT",
        "AMIT",
    ),
    Person(
        "business.head",
        "Demo Business Head",
        "Business Head, Team Rani",
        ("FX",),
        "BUSINESS_HEAD",
        "RANI",
        "HEAD",
    ),
    Person("commercial.head", "Demo Commercial Head", "Commercial Head", ("FX",), "COMMERCIAL_HEAD"),
    Person("management", "Demo Management", "Management", EVERY_COMPANY, "MANAGEMENT"),
    Person("accounts.head", "Demo Accounts Head", "Accounts Head", EVERY_COMPANY, "ACCOUNTS_HEAD"),
    Person("it.admin", "Demo IT Administrator", "System Administrator", EVERY_COMPANY, "SYSTEM_ADMIN"),
    Person(
        "dubai.merchandiser",
        "Demo Dubai Merchandiser",
        "Merchandiser, Dubai company only",
        ("IG",),
        "MERCHANT",
        "VANDANA",
    ),
)
BY_EMAIL = {p.email: p for p in PEOPLE}
