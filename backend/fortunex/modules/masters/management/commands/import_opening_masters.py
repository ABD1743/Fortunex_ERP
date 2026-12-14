"""Enter the opening master data (buyers, brands, suppliers, factories, seasons) from a workbook.

Example::

    python manage.py import_opening_masters masters.xlsx --email owner@fortunex.example
        --reason "Party master of Mozart, 2 December 2026"

Shows what it would do and changes nothing until ``--apply``. Safe to repeat: what the ERP already has
stays as it is. Runs with the database login, so only whoever deploys the ERP can use it. The layout of
the workbook is in docs/modules/master-data.md §9.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4
from zipfile import BadZipFile

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from fortunex.modules.masters.domain.opening import SHEETS, Row, WorkbookUnreadable, read_sheet
from fortunex.modules.masters.opening_import import OpeningImport, OpeningReport
from fortunex.platform.identity.models import User, UserCompanyAccess
from fortunex.platform.tenancy.db import apply_rls_context
from fortunex.shared_kernel.application.context import RequestContext, use_context
from fortunex.shared_kernel.domain.errors import DomainError


class Command(BaseCommand):
    help = "Enter buyers, brands, suppliers, factories and seasons from an Excel workbook."

    def add_arguments(self, parser):
        parser.add_argument("file", type=Path)
        parser.add_argument("--email", required=True, help="Who enters them")
        parser.add_argument("--reason", required=True, help="Where the data comes from; kept in the audit")
        parser.add_argument("--apply", action="store_true", help="Save. Without it nothing is changed.")

    def handle(self, *args, file: Path, email: str, reason: str, apply: bool, **options):
        user = User.objects.filter(email=email.strip().lower(), is_active=True).first()
        if user is None or user.group_id is None:
            raise CommandError(f"No active person with e-mail {email}.")
        sheets = _read(file)
        ctx = RequestContext(
            correlation_id=f"cli-{uuid4().hex[:12]}",
            user_id=user.pk,
            group_id=user.group_id,
            company_ids=tuple(
                UserCompanyAccess.objects.filter(user=user).values_list("company_id", flat=True)
            ),
            channel="import",
        )
        # One transaction: the workbook is entered completely or not at all.
        with transaction.atomic(), use_context(ctx):
            apply_rls_context(ctx)
            try:
                report = OpeningImport(user.group_id, reason).run(sheets)
            except DomainError as exc:
                raise CommandError(
                    " ".join(line for lines in exc.details.values() for line in lines) or exc.message
                ) from exc
            self._show(report)
            if report.problems:
                raise CommandError(f"{len(report.problems)} problem(s). Nothing was saved.")
            if not apply:
                transaction.set_rollback(True)
        self.stdout.write("Saved." if apply else "Nothing was saved. Add --apply to save.")

    def _show(self, report: OpeningReport) -> None:
        for sheet in SHEETS:
            self.stdout.write(
                f"{sheet:<10} {report.added.get(sheet, 0)} new, {report.kept.get(sheet, 0)} already there"
            )
        for title, lines in (("CHECK", report.check), ("PROBLEM", report.problems)):
            for line in lines:
                self.stdout.write(f"{title}  {line}")


def _read(file: Path) -> dict[str, list[Row]]:
    try:
        book = load_workbook(file, read_only=True, data_only=True)
    except (OSError, BadZipFile, InvalidFileException, KeyError, ValueError) as exc:
        raise CommandError(f"Cannot read {file}: {type(exc).__name__}") from exc
    try:
        found = {
            s.title: list(read_sheet(s.title, s.iter_rows(values_only=True)))
            for s in book.worksheets
            if s.title in SHEETS
        }
    except WorkbookUnreadable as exc:
        raise CommandError(str(exc)) from exc
    finally:
        book.close()
    if not any(found.values()):
        raise CommandError(f"No master data found. The sheets are called {', '.join(SHEETS)}.")
    return found
