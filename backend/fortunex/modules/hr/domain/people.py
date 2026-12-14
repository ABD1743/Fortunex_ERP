"""Reading Fortunex's two people lists (framework-free): the employee database of HR and the list of
ERP users with their roles. Columns are found by their heading, so moved columns do no harm."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

Row = Sequence[Any]
EMAIL = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")
EMPLOYEE_NO = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,19}$")

#: Job title of the user list → role (design role-and-data-scope.md §7).
ROLE_OF_TITLE = {
    "MANAGING DIRECTOR": "MANAGEMENT",
    "DIRECTOR": "MANAGEMENT",
    "BUSINESS HEAD": "BUSINESS_HEAD",
    "VP MERCHANDISING": "BUSINESS_HEAD",
    "MERCHANDISING MANAGER": "MERCH_MANAGER",
    "MERCHANDISER": "MERCHANT",
    "SENIOR MERCHANDISER": "MERCHANT",
    "DATA ENTRY": "DATA_ENTRY",
    "MANAGER PRODUCT DEVELOPMENT": "PD_MANAGER",
    "SR. MANAGER PRODUCT DEVELOPMENT": "PD_MANAGER",
    "MANAGER PRODUCTION": "PRODUCTION_MANAGER",
    "SR. MANAGER PRODUCTION": "PRODUCTION_MANAGER",
    "INTERNAL AUDIT": "INTERNAL_AUDIT",
    "HEAD LOGISTICS AND COMMERCIAL": "COMMERCIAL_HEAD",
    "EXECUTIVE LOGISTICS AND COMMERCIAL": "COMMERCIAL_EXEC",
    "HEAD ACCOUNT AND FINANCE": "ACCOUNTS_HEAD",
    "ACCOUNTS EXECUTIVE": "ACCOUNTS_EXEC",
    "HR": "HR",
    "SYSTEM ADMINISTRATOR": "SYSTEM_ADMIN",
}
#: Place in the team for each role that works in one.
TEAM_ROLE = {
    "BUSINESS_HEAD": "HEAD",
    "MERCH_MANAGER": "MANAGER",
    "MERCHANT": "MERCHANT",
    "DATA_ENTRY": "DATA_ENTRY",
    "PD_MANAGER": "PD",
    "PRODUCTION_MANAGER": "PRODUCTION",
    "TECHNICAL": "TECHNICAL",
}


class ListUnreadable(ValueError):
    """The file does not look like the list it should be."""


@dataclass(frozen=True, slots=True)
class EmployeeLine:
    row: int
    employee_no: str
    name: str
    position: str = ""
    department: str = ""
    section: str = ""
    employment_status: str = ""
    joined_on: date | None = None
    email: str = ""
    manager_no: str = ""


@dataclass(frozen=True, slots=True)
class UserLine:
    row: int
    name: str
    email: str
    title: str

    @property
    def role(self) -> str | None:
        return ROLE_OF_TITLE.get(" ".join(self.title.upper().split()))


def text(value: Any) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    cleaned = " ".join(str(value if value is not None else "").split())
    return "" if cleaned.upper() in ("N/A", "NA", "-", "NONE") else cleaned


def email(value: Any) -> str:
    cleaned = text(value).lower()
    return cleaned if EMAIL.match(cleaned) else ""


def _heading(value: Any) -> str:
    return re.sub(r"[^a-z]+", " ", text(value).lower().split("(")[0]).strip()


def _columns(rows: Sequence[Row], wanted: dict[str, str], what: str) -> tuple[int, dict[str, int]]:
    """The heading row and the place of each column; every heading in ``wanted`` must be there."""
    for number, row in enumerate(rows[:30]):
        found = {_heading(cell): place for place, cell in reversed(list(enumerate(row)))}
        if all(heading in found for heading in wanted.values()):
            return number, {name: found[heading] for name, heading in wanted.items()}
    raise ListUnreadable(f"This is not the {what}: it needs the columns {', '.join(wanted.values())}.")


def read_employees(rows: Sequence[Row]) -> tuple[list[EmployeeLine], list[str]]:
    start, at = _columns(
        rows,
        {
            "no": "employee id",
            "name": "employee name",
            "position": "position",
            "department": "department",
            "section": "section",
            "status": "employment status",
            "joined": "join date",
            "email": "email id",
            "manager": "reporting emp id",
        },
        "employee database",
    )
    lines, problems = [], []
    seen: dict[str, int] = {}
    for number, row in enumerate(rows[start + 1 :], start + 2):
        name, no = text(row[at["name"]]), text(row[at["no"]]).upper()
        if not name and not no:
            continue
        if not name or not EMPLOYEE_NO.match(no):
            problems.append(f"Row {number}: the name or the employee ID is missing or wrong.")
            continue
        if no in seen:
            problems.append(f"Row {number}: employee ID {no} is already used in row {seen[no]}.")
            continue
        seen[no] = number
        raw = text(row[at["email"]])
        address = email(raw)
        if raw and not address:
            problems.append(f"Row {number}: the e-mail of {no} is not a valid address.")
        joined = row[at["joined"]]
        lines.append(
            EmployeeLine(
                number,
                no,
                name,
                position=text(row[at["position"]]),
                department=text(row[at["department"]]),
                section=text(row[at["section"]]),
                employment_status=text(row[at["status"]]),
                joined_on=joined.date() if isinstance(joined, datetime) else None,
                email=address,
                manager_no=text(row[at["manager"]]).upper(),
            )
        )
    return lines, problems


def read_users(rows: Sequence[Row]) -> tuple[list[UserLine], list[str]]:
    start, at = _columns(rows, {"name": "full name", "email": "email", "role": "role"}, "user list")
    lines, problems = [], []
    seen: set[str] = set()
    for number, row in enumerate(rows[start + 1 :], start + 2):
        name, raw, title = (text(row[at[k]]) for k in ("name", "email", "role"))
        if not (name or raw):
            continue
        address = email(raw)
        if not name or not address:
            problems.append(f"Row {number}: the name or the e-mail is missing or wrong.")
            continue
        if address in seen:
            problems.append(f"Row {number}: this e-mail is in the list twice.")
            continue
        seen.add(address)
        line = UserLine(number, name, address, title)
        if line.role is None:
            problems.append(f"Row {number}: there is no role for the title '{title}'.")
        lines.append(line)
    return lines, problems


def shared_addresses(employees: Iterable[EmployeeLine]) -> dict[str, int]:
    """E-mail addresses several employees use: they identify nobody."""
    uses = Counter(e.email for e in employees if e.email)
    return {address: count for address, count in uses.items() if count > 1}


def teams_of_section(section: str, codes: Iterable[str]) -> list[str]:
    """Such as "Saifur's Team & Amits Team" → AMIT, SAIFUR. Only names of teams that exist."""
    words = re.findall(r"[A-Z]+", section.upper().replace("'S", ""))
    return sorted(c for c in codes if any(w in (c, f"{c}S") for w in words))
