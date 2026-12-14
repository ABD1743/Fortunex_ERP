"""Enter employees and logins from HR's employee database and the list of ERP users.

Shows what it would do and changes nothing until ``--apply``. It gives nobody a password: run
``issue_passwords`` afterwards. Names in its output are for the operator's screen only.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any
from zipfile import BadZipFile

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from fortunex.modules.hr.domain import people
from fortunex.modules.hr.people_import import Report, Start, enter_people
from fortunex.platform.access.operator import explain, find_group, operator_context
from fortunex.platform.tenancy.models import Company
from fortunex.shared_kernel.application.context import use_context
from fortunex.shared_kernel.domain.errors import DomainError


class Command(BaseCommand):
    help = "Enter employees, logins, roles and teams from two Excel lists."

    def add_arguments(self, parser):
        parser.add_argument("--employees", type=Path, required=True, help="HR's employee database (.xlsx)")
        parser.add_argument("--users", type=Path, help="The list of ERP users with their roles (.xlsx)")
        parser.add_argument("--companies", required=True, help="Company codes everyone may enter, e.g. FX,HL")
        parser.add_argument("--default", help="The company they start in; else the first one")
        parser.add_argument("--also", default="", help="Employee IDs that get a login without own e-mail")
        parser.add_argument(
            "--same",
            action="append",
            default=[],
            metavar="EMAIL=ID",
            help="This e-mail of the user list is this employee, where HR's list has another e-mail",
        )
        parser.add_argument("--group", default="FORTUNEX")
        parser.add_argument("--apply", action="store_true", help="Save. Without it nothing is changed.")

    def handle(self, *args, employees, users, companies, default, also, same, group, apply, **options):
        tenant = find_group(group)
        codes = [c.strip().upper() for c in companies.split(",") if c.strip()]
        found = {c.code: c for c in Company.objects.filter(group=tenant, is_active=True, code__in=codes)}
        first = (default or (codes[0] if codes else "")).upper()
        if not codes or set(codes) - set(found) or first not in found:
            raise CommandError("Unknown or missing company code.")
        staff, problems = _read(employees, people.read_employees)
        listed: list[people.UserLine] = []
        if users is not None:
            listed, more = _read(users, people.read_users)
            problems += more
        extra = frozenset(no.strip().upper() for no in also.split(",") if no.strip())
        start = Start(tuple(found[c] for c in codes), found[first])
        with transaction.atomic(), use_context(operator_context(tenant)):
            try:
                report = enter_people(tenant, staff, listed, start, also=extra, same=_same(same))
            except DomainError as exc:
                raise CommandError(explain(exc)) from exc
            if not apply:
                transaction.set_rollback(True)
        report.problems = problems + report.problems
        self._show(report)
        self.stdout.write(
            "Saved. Next: issue_passwords." if apply else "Nothing was saved. Add --apply to save."
        )

    def _show(self, report: Report) -> None:
        out = self.stdout.write
        out(f"Employees: {report.employees_new} new, {report.employees_changed} changed")
        out(f"Logins: {report.logins_new} new, {report.logins_kept} already there")
        out(f"Without a login: {len(report.no_email)} have no e-mail, {len(report.shared_email)} share one")
        for title, rows in (
            ("Roles given", [f"{role}: {name}" for role, name in sorted(report.roles)]),
            ("Teams", [f"{team}: {name}" for team, name in sorted(report.teams)]),
            ("Need a team, and have none", report.without_team),
            ("ERP users without an employee record (they sign in by e-mail)", report.not_employees),
            ("In the ERP but not in this employee list", report.not_in_file),
            ("CHECK", report.problems),
        ):
            if rows:
                out(f"{title} ({len(rows)})")
                for row in rows:
                    out(f"  {row}")


def _same(pairs: list[str]) -> dict[str, str]:
    out = {}
    for pair in pairs:
        address, _, no = pair.partition("=")
        if not people.email(address) or not no.strip():
            raise CommandError(f"--same must look like name@company.com=200123, not {pair}")
        out[people.email(address)] = no.strip().upper()
    return out


def _read[T](file: Path, reader: Callable[[Any], tuple[list[T], list[str]]]) -> tuple[list[T], list[str]]:
    """The first sheet that looks right."""
    try:
        book = load_workbook(file, read_only=True, data_only=True)
    except (OSError, BadZipFile, InvalidFileException, KeyError, ValueError) as exc:
        raise CommandError(f"Cannot read {file}: {type(exc).__name__}") from exc
    problem = "It has no sheets."
    try:
        for sheet in book.worksheets:
            try:
                lines, problems = reader(list(sheet.iter_rows(values_only=True)))
            except people.ListUnreadable as exc:
                problem = str(exc)
                continue
            if lines:
                return lines, problems
            problem = "It has no people."
    finally:
        book.close()
    raise CommandError(f"{file.name}: {problem}")
