"""Enter employees, logins, roles and teams from Fortunex's two lists, in one go or not at all.

Repeating it is safe: people are recognised by employee ID and e-mail. It updates what HR's list says
about a person, and never takes a role, a team or a company away.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from uuid import UUID

from django.db import transaction

from fortunex.modules.hr.domain import people
from fortunex.modules.hr.domain.people import EmployeeLine, UserLine
from fortunex.modules.hr.models import Employee
from fortunex.platform.access.models import BusinessTeam, BusinessTeamMember, UserRole
from fortunex.platform.access.services import LIVE, RoleGrant, grant_role
from fortunex.platform.identity.models import User
from fortunex.platform.identity.services import give_companies
from fortunex.platform.tenancy.models import Company, TenantGroup
from fortunex.shared_kernel.domain.errors import DomainError, ValidationFailed

REASON = "First set-up from the approved list of ERP users"


@dataclass(frozen=True, slots=True)
class Start:
    """Where everybody in the lists may work, and the company they start in."""

    companies: tuple[Company, ...]
    default: Company


@dataclass
class Report:
    """What was done, for the operator's screen; written nowhere."""

    employees_new: int = 0
    employees_changed: int = 0
    logins_new: int = 0
    logins_kept: int = 0
    no_email: list[str] = field(default_factory=list)  # employee IDs
    shared_email: list[str] = field(default_factory=list)
    roles: list[tuple[str, str]] = field(default_factory=list)  # (role, person)
    teams: list[tuple[str, str]] = field(default_factory=list)  # (team, person)
    without_team: list[str] = field(default_factory=list)
    not_employees: list[str] = field(default_factory=list)  # in the user list, unknown to HR
    not_in_file: list[str] = field(default_factory=list)  # known here, missing in HR's list
    problems: list[str] = field(default_factory=list)


@transaction.atomic
def enter_people(
    tenant: TenantGroup,
    employees: list[EmployeeLine],
    users: list[UserLine],
    start: Start,
    also: frozenset[str] = frozenset(),
    same: Mapping[str, str] | None = None,
) -> Report:
    """``also``: employee IDs that get a login although they have no mailbox of their own.
    ``same``: e-mail in the user list → the employee it belongs to, where HR's list has another one."""
    address_of = _pairs(same or {}, employees, users)
    unknown = sorted((also | set(address_of)) - {e.employee_no for e in employees})
    if unknown:
        raise ValidationFailed(f"These employee IDs are not in the list: {', '.join(unknown)}.")
    report = Report()
    stored = _store_employees(tenant, employees, report)
    shared = people.shared_addresses(employees)
    logins: dict[str, User] = {}  # by e-mail
    sections: dict[str, str] = {}
    for line in employees:
        own = address_of.get(line.employee_no) or (line.email if line.email not in shared else "")
        if not own and line.employee_no not in also:
            (report.shared_email if line.email else report.no_email).append(line.employee_no)
            continue
        user = _login_of(tenant, stored[line.employee_no], own, report)
        if user is None:
            continue
        give_companies(user, start.companies, start.default)
        if own:
            logins[own] = user
            sections[own] = line.section
    for person in users:
        if person.email not in logins:
            found = User.objects.filter(email=person.email).first()
            user = _store_user(tenant, found, person.email, person.name, None, person.title.title(), report)
            give_companies(user, start.companies, start.default)
            logins[person.email] = user
            where = "several employees share it" if person.email in shared else "not in the employee list"
            report.not_employees.append(f"{person.name} <{person.email}>: {where}")
    _roles(tenant, users, logins, sections, report)
    return report


def _pairs(same: Mapping[str, str], employees: list[EmployeeLine], users: list[UserLine]) -> dict[str, str]:
    """Employee ID → e-mail. One login for one person, and nobody else's address."""
    shared = people.shared_addresses(employees)
    listed = {u.email for u in users}
    for address, no in same.items():
        holders = {e.employee_no for e in employees if e.email == address}
        if address not in listed:
            raise ValidationFailed(f"{address} is not in the user list.")
        if holders - {no} and address not in shared:
            raise ValidationFailed(f"{address} belongs to another employee.")
    found = {no: address for address, no in same.items()}
    if len(found) != len(same):
        raise ValidationFailed("An employee can have one login only.")
    return found


def _store_employees(tenant: TenantGroup, lines: list[EmployeeLine], report: Report) -> dict[str, Employee]:
    known = {e.employee_no: e for e in Employee.objects.filter(group=tenant).select_related("user")}
    report.not_in_file = sorted(set(known) - {line.employee_no for line in lines})
    for line in lines:
        values = {
            "full_name": line.name,
            "position": line.position,
            "department": line.department,
            "section": line.section,
            "employment_status": line.employment_status,
            "joined_on": line.joined_on,
            "work_email": line.email,
        }
        row = known.get(line.employee_no)
        if row is None:
            known[line.employee_no] = Employee.objects.create(
                group=tenant, employee_no=line.employee_no, **values
            )
            report.employees_new += 1
        elif any(getattr(row, k) != v for k, v in values.items()):
            for name, value in values.items():
                setattr(row, name, value)
            row.save()
            report.employees_changed += 1
    for line in lines:  # when everybody is there
        row, manager = known[line.employee_no], known.get(line.manager_no)
        wanted = manager.pk if manager is not None and manager.pk != row.pk else None
        if row.reports_to_id != wanted:
            row.reports_to_id = wanted
            row.save(update_fields=["reports_to"])
    return known


def _login_of(tenant: TenantGroup, row: Employee, address: str, report: Report) -> User | None:
    """The employee's login. An address that is now this person's, but still belongs to somebody else's
    login, gives nothing: they would get that person's rights."""
    owner = User.objects.filter(email=address).first() if address else None
    employee = Employee.objects.filter(user=owner).first() if owner else None
    if owner is not None and (
        (employee is not None and employee.pk != row.pk) or (row.user_id and row.user_id != owner.pk)
    ):
        report.problems.append(f"{row.employee_no}: their e-mail belongs to the login of somebody else.")
        return None
    user = _store_user(
        tenant, row.user or owner, address, row.full_name, row.employee_no, row.position, report
    )
    if row.user_id != user.pk:
        row.user = user
        row.save(update_fields=["user"])
    return user


def _store_user(
    tenant: TenantGroup,
    user: User | None,
    address: str,
    name: str,
    no: str | None,
    title: str,
    report: Report,
) -> User:
    if user is None:
        report.logins_new += 1
        return User.objects.create_user(
            email=address or None, display_name=name, group=tenant, sign_in_name=no, job_title=title[:120]
        )
    if user.group_id != tenant.pk:
        raise ValidationFailed("One of these people belongs to another group.")
    report.logins_kept += 1
    wanted = {"display_name": name, "job_title": title[:120], **({"sign_in_name": no} if no else {})}
    if address:
        wanted["email"] = address
    if any(getattr(user, k) != v for k, v in wanted.items()):
        for key, value in wanted.items():
            setattr(user, key, value)
        user.save()
    return user


def _roles(
    tenant: TenantGroup,
    users: list[UserLine],
    logins: dict[str, User],
    sections: dict[str, str],
    report: Report,
) -> None:
    teams = {t.code: t for t in BusinessTeam.objects.filter(group=tenant, is_active=True)}
    for person in users:
        if person.role is None:
            continue  # read_users told about it
        user = logins[person.email]
        if not _has_role(user.pk, person.role):
            try:
                grant_role(tenant.pk, RoleGrant(user.pk, person.role, REASON))
            except DomainError as exc:
                why = " ".join([exc.message, *(m for lines in exc.details.values() for m in lines)])
                report.problems.append(f"{person.name}: {why}")
                continue
            report.roles.append((person.role, person.name))
        team_role = people.TEAM_ROLE.get(person.role)
        if team_role is None:
            continue
        for code in people.teams_of_section(sections.get(person.email, ""), teams):
            if not BusinessTeamMember.objects.filter(business_team=teams[code], user=user).exists():
                BusinessTeamMember.objects.create(
                    group=tenant, business_team=teams[code], user=user, team_role=team_role
                )
                report.teams.append((code, person.name))
        if not BusinessTeamMember.objects.filter(user=user).exists():
            report.without_team.append(person.name)


def _has_role(user_id: UUID, role: str) -> bool:
    return UserRole.objects.filter(user_id=user_id, role__code=role, status__in=LIVE).exists()
