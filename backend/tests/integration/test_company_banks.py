"""Bank accounts of the companies in PostgreSQL and through the API (invented numbers only)."""

from __future__ import annotations

from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection, transaction
from openpyxl import Workbook

from fortunex.modules.masters import company_banks as banks
from fortunex.modules.masters.models import CompanyBankAccount, Party
from fortunex.modules.masters.permissions import (
    MANAGE_COMPANY_BANKS,
    VERIFY_COMPANY_BANKS,
    VIEW_BANK_NUMBERS,
)
from fortunex.platform.audit.models import AuditLog
from fortunex.platform.identity.models import User, UserCompanyAccess
from fortunex.shared_kernel.application import authorization
from fortunex.shared_kernel.application.context import RequestContext, use_context
from fortunex.shared_kernel.domain.errors import BusinessRuleViolation, NotFound, ValidationFailed
from tests.integration.approvals_support import ctx

pytestmark = pytest.mark.postgres
NUMBER = "012-345678-999"
VALUES = {"bank_name": "First Bank Limited", "swift_code": "FRSTHKHH", "account_no": NUMBER}


@pytest.fixture
def second(tenant):
    user = User.objects.create_user(
        email="second@fortunex.example", display_name="Second Person", group=tenant["group"]
    )
    UserCompanyAccess.objects.create(user=user, company=tenant["fx"], is_default=True)
    return user


@pytest.fixture
def as_user(tenant):
    def run(fn, *args, user=None):
        with use_context(ctx(tenant, user or tenant["user"])):
            return fn(*args)

    return run


def create(tenant, as_user, **extra) -> CompanyBankAccount:
    return as_user(banks.create_bank_account, tenant["fx"].pk, {**VALUES, **extra})


def test_numbers_are_stored_encrypted_and_never_audited(tenant, as_user):
    row = create(tenant, as_user)
    assert row.account_no_masked == "•••• 8999"
    assert row.beneficiary_name == "Fortunex Limited"
    assert (row.bank.code, row.bank.status, row.bank.country_id) == ("FRSTHKHH", "ACTIVE", "HK")
    with connection.cursor() as c:
        c.execute("SELECT t::text FROM core.company_bank_account t")
        assert "345678" not in c.fetchone()[0]
        c.execute("SELECT string_agg(changes::text, ' ') FROM audit.audit_log")
        assert "345678" not in c.fetchone()[0]
    assert as_user(banks.reveal_numbers, row.pk).account_no == NUMBER
    look = AuditLog.objects.get(action="REVEAL")
    assert (look.actor_user_id, look.company_id) == (tenant["user"].pk, tenant["fx"].pk)


def test_a_second_person_verifies_and_changes_need_a_new_check(tenant, as_user, second):
    row = create(tenant, as_user)
    with pytest.raises(banks.SecondPersonRequired):
        as_user(banks.verify_bank_account, row.pk, row.row_version)
    row = as_user(banks.verify_bank_account, row.pk, row.row_version, user=second)
    assert row.verified_by == second

    same = {"account_no": NUMBER, "branch_name": "Central"}
    row = as_user(banks.update_bank_account, row.pk, row.row_version, same)
    assert row.verified_by == second  # nothing that moves money changed

    for change in (
        {"account_no": "012-345678-000"},
        {"swift_code": "FRSTHKHHXXX"},
        {"currency": "USD"},
        {"beneficiary_name": "Somebody Else"},
    ):
        row = as_user(banks.update_bank_account, row.pk, row.row_version, change)
        assert row.verified_by is None, change
        assert row.details_changed_by == tenant["user"]
        row = as_user(banks.verify_bank_account, row.pk, row.row_version, user=second)


def test_the_database_refuses_self_verification(tenant, as_user):
    row = create(tenant, as_user)
    with pytest.raises(IntegrityError, match="company_bank_second_person_chk"), transaction.atomic():
        CompanyBankAccount.objects.filter(pk=row.pk).update(
            verified_by=tenant["user"], verified_at=row.created_at
        )


def test_duplicates_and_accounts_without_a_number(tenant, as_user, second):
    create(tenant, as_user)
    with pytest.raises(BusinessRuleViolation, match="already entered"):
        create(tenant, as_user, account_no="012345678999")
    create(tenant, as_user, currency="USD")  # one row per currency
    empty = create(tenant, as_user, swift_code="SCNDHKHH", bank_name="Second", account_no="")
    with pytest.raises(BusinessRuleViolation, match="Enter the account number"):
        as_user(banks.verify_bank_account, empty.pk, empty.row_version, user=second)
    with pytest.raises(BusinessRuleViolation, match="still without"):
        create(tenant, as_user, swift_code="SCNDHKHH", account_no="")


def test_only_one_default_account_per_currency(tenant, as_user):
    a = create(tenant, as_user, is_default_collection=True)
    b = create(tenant, as_user, account_no="555566667777", is_default_collection=True)
    a.refresh_from_db()
    assert (a.is_default_collection, b.is_default_collection) == (False, True)
    with pytest.raises(ValidationFailed):
        as_user(banks.update_bank_account, b.pk, b.row_version, {"is_active": False})


def test_a_swift_code_of_another_party_is_refused(tenant, as_user):
    Party.objects.create(
        group=tenant["group"], code="FRSTHKHH", name="Buyer", name_key="BUYER", country_id="HK"
    )
    with pytest.raises(ValidationFailed) as caught:
        create(tenant, as_user)
    assert "swift_code" in caught.value.details


def test_missing_key_refuses_numbers_but_not_banks(tenant, as_user, settings):
    settings.FORTUNEX = {**settings.FORTUNEX, "FIELD_ENCRYPTION_KEYS": []}
    with pytest.raises(BusinessRuleViolation, match="FIELD_ENCRYPTION_KEYS"):
        create(tenant, as_user)
    assert create(tenant, as_user, account_no="").account_no_masked == ""


def test_other_companies_are_invisible(tenant, as_user, as_app_role):
    row = create(tenant, as_user)
    with pytest.raises(ValidationFailed):
        as_user(banks.create_bank_account, tenant["ig"].pk, VALUES)
    other = RequestContext(
        correlation_id="t",
        user_id=tenant["user"].pk,
        group_id=tenant["group"].pk,
        company_ids=(tenant["ig"].pk,),
    )
    with as_app_role(other):
        assert CompanyBankAccount.objects.count() == 0
        with pytest.raises(NotFound):
            banks.reveal_numbers(row.pk)


# --- API -------------------------------------------------------------------------------------------
@pytest.fixture
def allow(tenant):
    """Grants the given permissions, in Fortunex Limited only."""
    granted: set[str] = set()

    class Checker:
        def has_permission(self, context, permission, *, company_id=None):
            return permission in granted and company_id == tenant["fx"].pk

    before = authorization.get_permission_checker()
    authorization.set_permission_checker(Checker())
    yield granted
    authorization.set_permission_checker(before)


def test_api_shows_masked_numbers_and_checks_each_permission(tenant, api, allow, second):
    client, other = api(tenant["user"]), api(second)
    url = "/api/v1/masters/company-banks"
    body = {**VALUES, "company_id": str(tenant["fx"].pk)}
    assert client.post(url, body, format="json").status_code == 403
    allow.add(MANAGE_COMPANY_BANKS)
    made = client.post(url, body, format="json")
    assert made.status_code == 201, made.content
    assert "345678" not in made.content.decode()
    row = made.json()
    assert row["entered_by_me"] is True
    listed = other.get(url)
    assert [r["account_no_masked"] for r in listed.json()] == ["•••• 8999"]
    assert listed.json()[0]["entered_by_me"] is False

    item = f"{url}/{row['id']}"
    assert other.post(f"{item}/numbers").status_code == 403
    assert other.post(f"{item}/verify", {"row_version": 1}, format="json").status_code == 403
    allow.update({VERIFY_COMPANY_BANKS, VIEW_BANK_NUMBERS})
    seen = other.post(f"{item}/numbers")
    assert seen.json() == {"account_no": NUMBER, "iban": ""}
    assert seen["Cache-Control"] == "no-store"
    mine = client.post(f"{item}/verify", {"row_version": 1}, format="json")
    assert (mine.status_code, mine.json()["code"]) == (422, "second_person_required")
    done = other.post(f"{item}/verify", {"row_version": 1}, format="json")
    assert done.json()["verified_by"] == "Second Person"
    changed = client.patch(item, {"row_version": 2, "branch_name": "Central"}, format="json")
    assert changed.json()["verified_by"] == "Second Person"
    assert client.patch(item, {"row_version": 2, "branch_name": "X"}, format="json").status_code == 409


# --- import ----------------------------------------------------------------------------------------
@pytest.fixture
def workbook(tmp_path):
    book = Workbook()
    sheet = book.active
    sheet.title = "FORTUNEX BANK DETAIL"
    for i, line in enumerate(
        ["FORTUNEX BANK DETAIL", None, "First Bank Limited", "1 Any Street, Hong Kong",
         f"ACCOUNT NO- {NUMBER}", "SWIFT: FRSTHKHH", None,
         "Second Bank", "Address: 2 Any Street", "A/C NO. 777788889999", "SWIFT CODE: SCNDHKHHXXX"], 2,
    ):  # fmt: skip
        sheet.cell(row=i, column=2, value=line)
    path = tmp_path / "banks.xlsx"
    book.save(path)
    return path


def run(path, *args) -> str:
    out = StringIO()
    call_command("import_company_banks", str(path), "--email", "merchant@fortunex.example", *args, stdout=out)
    return out.getvalue()


def test_import_previews_then_saves_once(tenant, workbook):
    text = run(workbook)
    assert "Nothing was saved" in text
    assert "345678" not in text
    assert CompanyBankAccount.objects.count() == 0

    run(workbook, "--skip-account-numbers", "--apply")
    assert set(CompanyBankAccount.objects.values_list("account_no_masked", flat=True)) == {""}
    assert run(workbook, "--apply").count("number ") == 2  # completed, not entered twice
    assert CompanyBankAccount.objects.count() == 2
    assert run(workbook, "--apply").count("exists ") == 2
    row = CompanyBankAccount.objects.get(swift_code="FRSTHKHH")
    assert (row.account_no_masked, row.bank_address) == ("•••• 8999", "1 Any Street, Hong Kong")
    assert row.verified_by is None


def test_import_saves_nothing_when_something_is_wrong(tenant, workbook, tmp_path):
    with pytest.raises(CommandError, match="problem"):
        run(workbook, "--company", "FORTUNEX BANK DETAIL=IG", "--apply")
    assert Party.objects.count() == 0
    with pytest.raises(CommandError, match="Cannot read"):
        run(tmp_path / "missing.xlsx")
