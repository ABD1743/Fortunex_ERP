"""Enter the companies' bank accounts from the bank-details workbook (one sheet per company).

Shows what it read and changes nothing until ``--apply``. Numbers are only ever printed masked.
Safe to repeat: known accounts are skipped, and an account entered earlier without a number gets it.
Everything stays unverified until another person has checked it on the Companies screen.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4
from zipfile import BadZipFile

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from fortunex.modules.masters import company_banks as banks
from fortunex.modules.masters.domain import banking
from fortunex.modules.masters.domain.banking import BankBlock, company_of_sheet, read_blocks
from fortunex.modules.masters.models import CompanyBankAccount
from fortunex.platform.identity.models import User, UserCompanyAccess
from fortunex.platform.tenancy.models import Company
from fortunex.shared_kernel.application.context import RequestContext, use_context
from fortunex.shared_kernel.domain.errors import DomainError


class Command(BaseCommand):
    help = "Enter the companies' bank accounts from an Excel workbook."

    def add_arguments(self, parser):
        parser.add_argument("file", type=Path)
        parser.add_argument("--email", required=True, help="Who enters them. Another person verifies.")
        parser.add_argument(
            "--company", action="append", default=[], metavar="SHEET=CODE",
            help="Company of a sheet when its name does not say it",
        )  # fmt: skip
        parser.add_argument(
            "--skip-account-numbers", action="store_true", help="Enter the banks only; numbers follow later"
        )
        parser.add_argument("--apply", action="store_true", help="Save. Without it nothing is changed.")

    def handle(
        self, *args, file: Path, email: str, company: list[str], skip_account_numbers: bool, apply: bool, **kw
    ):
        user = User.objects.filter(email=email.strip().lower(), is_active=True).first()
        if user is None or user.group_id is None:
            raise CommandError(f"No active person with e-mail {email}.")
        companies = {c.code: c for c in Company.objects.filter(group_id=user.group_id, is_active=True)}
        allowed = set(UserCompanyAccess.objects.filter(user=user).values_list("company_id", flat=True))
        chosen = dict(pair.split("=", 1) for pair in company if "=" in pair)
        context = RequestContext(
            correlation_id=f"cli-{uuid4().hex[:12]}",
            user_id=user.pk,
            group_id=user.group_id,
            company_ids=tuple(c.pk for c in companies.values() if c.pk in allowed),
            channel="import",
        )
        problems = 0
        # One transaction: a file is entered completely or not at all.
        with transaction.atomic(), use_context(context):
            for block in _read(file):
                code = chosen.get(block.sheet)
                found = [code.upper()] if code else company_of_sheet(
                    block, [(c.code, c.legal_name) for c in companies.values()]
                )  # fmt: skip
                where = f"{block.sheet}: {block.bank_name or '(no bank name)'}"
                if len(found) != 1 or found[0] not in companies:
                    self.stdout.write(f'PROBLEM  {where}: which company? Use --company "{block.sheet}=CODE"')
                    problems += 1
                    continue
                try:
                    done, row = _enter(companies[found[0]], block, skip_account_numbers)
                except DomainError as exc:
                    details = " ".join(line for lines in exc.details.values() for line in lines)
                    self.stdout.write(f"PROBLEM  {found[0]}  {where}: {details or exc.message}")
                    problems += 1
                    continue
                number = row.account_no_masked or row.iban_masked or "without number"
                self.stdout.write(f"{done:<8} {found[0]}  {row.bank.name}  {row.swift_code}  {number}")
                if row.numbers_differ:
                    self.stdout.write(
                        "  CHECK  The IBAN does not contain this account number. One may be wrong."
                    )
            if problems:
                raise CommandError(f"{problems} problem(s). Nothing was saved.")
            if not apply:
                transaction.set_rollback(True)
                self.stdout.write("Nothing was saved. Add --apply to save.")
            else:
                self.stdout.write("Saved. Another person now has to verify the accounts.")


def _read(file: Path) -> list[BankBlock]:
    try:
        book = load_workbook(file, read_only=True, data_only=True)
    except (OSError, BadZipFile, InvalidFileException, KeyError, ValueError) as exc:
        raise CommandError(f"Cannot read {file}: {type(exc).__name__}") from exc
    try:
        blocks = [
            block
            for sheet in book.worksheets
            for block in read_blocks(
                sheet.title,
                [" ".join(str(v) for v in row if v is not None) for row in sheet.iter_rows(values_only=True)],
            )
        ]
    finally:
        book.close()
    if not blocks:
        raise CommandError("No bank accounts found in the file.")
    return blocks


def _enter(company: Company, block: BankBlock, skip_numbers: bool) -> tuple[str, CompanyBankAccount]:
    """Create the account, complete one entered without a number, or leave a known one alone."""
    numbers = {} if skip_numbers else {"account_no": block.account_no, "iban": block.iban}
    swift = banking.clean_swift(block.swift_code)
    known = banks.bank_accounts().filter(company=company, swift_code=swift)
    masked = (
        banking.mask(banking.clean_account_no(block.account_no)),
        banking.mask(banking.clean_iban(block.iban)),
    )
    for row in known:
        if skip_numbers or (row.account_no_masked, row.iban_masked) == masked:
            return "exists", row
    empty = next((r for r in known if not (r.account_no_masked or r.iban_masked)), None)
    if empty is not None:
        return "number", banks.update_bank_account(empty.pk, empty.row_version, numbers)
    values = {
        "bank_name": block.bank_name,
        "swift_code": swift,
        "bank_address": block.address,
        **({"beneficiary_name": block.beneficiary} if block.beneficiary else {}),
        **numbers,
    }
    return "new", banks.create_bank_account(company.pk, values)
