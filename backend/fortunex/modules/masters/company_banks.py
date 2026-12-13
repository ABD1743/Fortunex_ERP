"""Bank accounts of the group's own companies (guide: docs/modules/company-banks.md).

Entering and checking are two people's work: whoever enters or changes bank details can never be the
one who verifies them, and a change of the details takes an earlier verification away.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import QuerySet
from django.utils import timezone

from fortunex.modules.masters.domain import banking, rules
from fortunex.modules.masters.domain.banking import BankPurpose
from fortunex.modules.masters.domain.rules import PartyRole, PartyStatus
from fortunex.modules.masters.models import (
    CompanyBankAccount,
    Country,
    Currency,
    Party,
    PartyRoleAssignment,
)
from fortunex.platform.audit import writer as audit
from fortunex.platform.tenancy.models import Company
from fortunex.shared_kernel.application.context import RequestContext, current_context
from fortunex.shared_kernel.domain.errors import (
    AuthenticationRequired,
    BusinessRuleViolation,
    ConcurrencyConflict,
    NotFound,
    ValidationFailed,
)
from fortunex.shared_kernel.infrastructure import field_crypto

#: What the caller may send. ``company_id`` only when creating.
FIELDS = frozenset(
    {
        "bank_name",
        "swift_code",
        "beneficiary_name",
        "branch_name",
        "bank_address",
        "account_no",
        "iban",
        "currency",
        "purpose",
        "is_default_collection",
        "is_active",
    }
)
#: Money goes elsewhere when one of these changes, so a changed value must be checked again.
_VERIFIED_FIELDS = ("bank_id", "swift_code", "beneficiary_name", "currency_id")


class SecondPersonRequired(BusinessRuleViolation):
    code = "second_person_required"
    default_message = "You entered these bank details. Another person has to check them."


def _ctx() -> RequestContext:
    ctx = current_context()
    if ctx is None or ctx.user_id is None or ctx.group_id is None:
        raise AuthenticationRequired()
    return ctx


def _user_id() -> UUID:
    user_id = _ctx().user_id
    if user_id is None:
        raise AuthenticationRequired()
    return user_id


# --- queries ---------------------------------------------------------------------------------------
def bank_accounts() -> QuerySet[CompanyBankAccount]:
    """Accounts of the companies the user works in. Numbers stay encrypted."""
    return (
        CompanyBankAccount.objects.filter(company_id__in=_ctx().company_ids)
        .select_related("company", "bank", "verified_by", "details_changed_by")
        .defer("account_no_enc", "iban_enc")
        .order_by("company__code", "bank__name", "currency_id", "created_at")
    )


def get_bank_account(account_id: UUID) -> CompanyBankAccount:
    row = bank_accounts().filter(pk=account_id).first()
    if row is None:
        raise NotFound("Bank account not found.")
    return row


# --- commands --------------------------------------------------------------------------------------
def create_bank_account(company_id: UUID, values: Mapping[str, Any]) -> CompanyBankAccount:
    company = _locked_company(company_id)
    missing = {k: ["This field is required."] for k in ("bank_name", "swift_code") if not values.get(k)}
    if missing:
        raise ValidationFailed(details=missing)
    row = CompanyBankAccount(company=company, details_changed_by_id=_user_id())
    _apply(row, {"beneficiary_name": company.legal_name, **values}, company)
    _save(row)
    return get_bank_account(row.pk)


def update_bank_account(account_id: UUID, row_version: int, values: Mapping[str, Any]) -> CompanyBankAccount:
    row = _locked(account_id, row_version)
    before = {name: getattr(row, name) for name in _VERIFIED_FIELDS}
    number_changed = _apply(row, values, row.company)
    if number_changed or any(getattr(row, name) != value for name, value in before.items()):
        row.details_changed_by_id = _user_id()
        row.verified_by = None
        row.verified_at = None
    _save(row)
    return get_bank_account(row.pk)


def verify_bank_account(account_id: UUID, row_version: int) -> CompanyBankAccount:
    """A second person compared the details with the bank's own letter."""
    ctx = _ctx()
    row = _locked(account_id, row_version)
    if row.verified_by_id is not None:
        raise BusinessRuleViolation("These bank details are already verified.")
    if row.details_changed_by_id == ctx.user_id:
        raise SecondPersonRequired()
    if not (row.account_no_masked or row.iban_masked):
        raise BusinessRuleViolation("Enter the account number or IBAN before the details can be verified.")
    row.verified_by_id = ctx.user_id
    row.verified_at = timezone.now()
    _save(row)
    return get_bank_account(row.pk)


@dataclass(frozen=True, slots=True)
class BankNumbers:
    account_no: str
    iban: str


def reveal_numbers(account_id: UUID) -> BankNumbers:
    """The full numbers. Who looked, and when, is written to the audit trail."""
    row = CompanyBankAccount.objects.filter(pk=account_id, company_id__in=_ctx().company_ids).first()
    if row is None:
        raise NotFound("Bank account not found.")
    numbers = _numbers(row)
    audit.record(
        action="REVEAL",
        entity_type=row._meta.label_lower,
        entity_id=str(row.pk),
        changes={"shown": ["account_no", "iban"]},
        company_id=row.company_id,
    )
    return numbers


# --- helpers ---------------------------------------------------------------------------------------
def _locked_company(company_id: UUID) -> Company:
    """Also serialises writers of one company, so the duplicate check below cannot be raced."""
    ctx = _ctx()
    company = (
        Company.objects.select_for_update(no_key=True)
        .filter(pk=company_id, group_id=ctx.group_id, is_active=True)
        .first()
        if company_id in ctx.company_ids
        else None
    )
    if company is None:
        raise ValidationFailed(details={"company_id": ["Choose one of your companies."]})
    return company


def _locked(account_id: UUID, row_version: int) -> CompanyBankAccount:
    company_id = get_bank_account(account_id).company_id
    _locked_company(company_id)
    row = CompanyBankAccount.objects.select_for_update().get(pk=account_id)
    if row.row_version != row_version:
        raise ConcurrencyConflict()
    return row


def _numbers(row: CompanyBankAccount) -> BankNumbers:
    return BankNumbers(
        account_no=field_crypto.decrypt(row.account_no_enc) if row.account_no_enc else "",
        iban=field_crypto.decrypt(row.iban_enc) if row.iban_enc else "",
    )


def _apply(row: CompanyBankAccount, values: Mapping[str, Any], company: Company) -> bool:
    """Set the cleaned values; returns whether the account number or IBAN is another one now."""
    unknown = set(values) - FIELDS
    if unknown:
        raise ValidationFailed(details={k: ["This field cannot be changed here."] for k in sorted(unknown)})
    if "swift_code" in values or "bank_name" in values:
        swift = banking.clean_swift(values.get("swift_code", row.swift_code))
        if row._state.adding or banking.bank_of(swift) != banking.bank_of(row.swift_code):
            row.bank = _bank(company.group_id, swift, values.get("bank_name", ""))
        row.swift_code = swift
    if "beneficiary_name" in values:
        row.beneficiary_name = rules.clean_name(values["beneficiary_name"], "beneficiary_name")
    if "branch_name" in values:
        row.branch_name = rules.optional_text(values["branch_name"], "branch_name", 100)
    if "bank_address" in values:
        row.bank_address = rules.optional_text(values["bank_address"], "bank_address", 300)
    if "currency" in values:
        row.currency = _currency(values["currency"])
    if "purpose" in values:
        purpose = rules.clean_choices([values["purpose"]], BankPurpose, "purpose")
        row.purpose = purpose[0]
    for name in ("is_default_collection", "is_active"):
        if name in values:
            setattr(row, name, bool(values[name]))
    if row.is_default_collection and (not row.is_active or row.purpose == BankPurpose.PAYMENT):
        raise ValidationFailed(
            details={
                "is_default_collection": ["Only an active account that receives money can be the default."]
            }
        )
    return _apply_numbers(row, values)


def _apply_numbers(row: CompanyBankAccount, values: Mapping[str, Any]) -> bool:
    changed = False
    if "account_no" in values or "iban" in values:
        old = _numbers(row)
        new = BankNumbers(
            account_no=banking.clean_account_no(values.get("account_no", old.account_no)),
            iban=banking.clean_iban(values.get("iban", old.iban)),
        )
        changed = new != old
        if changed:
            row.account_no_masked = banking.mask(new.account_no)
            row.account_no_enc = field_crypto.encrypt(new.account_no) if new.account_no else None
            row.iban_masked = banking.mask(new.iban)
            row.iban_enc = field_crypto.encrypt(new.iban) if new.iban else None
            row.numbers_differ = banking.numbers_differ(new.account_no, new.iban)
    _guard_duplicate(row)
    return changed


def _guard_duplicate(row: CompanyBankAccount) -> None:
    """One row per account and currency. A company has a handful of accounts, so they are compared
    decrypted; no searchable fingerprint of a number is kept."""
    others = CompanyBankAccount.objects.filter(
        company_id=row.company_id, bank_id=row.bank_id, currency=row.currency
    ).exclude(pk=row.pk)
    if not (row.account_no_masked or row.iban_masked):
        if others.filter(account_no_masked="", iban_masked="").exists():
            raise BusinessRuleViolation("This bank is already entered, still without an account number.")
        return
    mine = _numbers(row)
    for other in others.exclude(account_no_masked="", iban_masked=""):
        theirs = _numbers(other)
        if banking.same_number(mine.account_no, theirs.account_no) or banking.same_number(
            mine.iban, theirs.iban
        ):
            raise BusinessRuleViolation("This account is already entered for the company and currency.")


def _currency(code: str | None) -> Currency | None:
    if not code:
        return None
    currency = Currency.objects.filter(code=code.upper(), is_active=True).first()
    if currency is None:
        raise ValidationFailed(details={"currency": ["Choose a currency that is in use."]})
    return currency


def _bank(group_id: UUID, swift: str, name: str) -> Party:
    """The bank as a party, found by its SWIFT code and created when new.

    It needs no approval of its own: a bank is only ever used through an account, and every account
    is checked by a second person against the bank's letter.
    """
    code = banking.bank_of(swift)
    bank = Party.objects.filter(group_id=group_id, code=code).first()
    if bank is not None:
        if bank.merged_into is not None:
            bank = bank.merged_into
        if not bank.roles.filter(role=PartyRole.BANK.value).exists():
            raise ValidationFailed(
                details={"swift_code": [f"{bank.code} is {bank.name}, which is not a bank."]}
            )
        return bank
    if not (name or "").strip():
        raise ValidationFailed(details={"bank_name": ["This bank is new. Enter its name."]})
    country = Country.objects.filter(code=banking.country_of(swift)).first()
    if country is None:
        raise ValidationFailed(details={"swift_code": ["Letters 5 and 6 must be a country, e.g. HK."]})
    clean = rules.clean_name(name, "bank_name")
    try:
        with transaction.atomic():
            bank = Party.objects.create(
                group_id=group_id,
                code=code,
                name=clean,
                name_key=rules.name_key(clean) or clean.upper(),
                country=country,
                status=PartyStatus.ACTIVE.value,
            )
            PartyRoleAssignment.objects.create(group_id=group_id, party=bank, role=PartyRole.BANK.value)
    except IntegrityError as exc:
        raise ConcurrencyConflict() from exc  # somebody entered the same bank a moment ago
    return bank


def _save(row: CompanyBankAccount) -> None:
    if row.is_default_collection:
        previous = CompanyBankAccount.objects.filter(
            company_id=row.company_id, currency=row.currency, is_default_collection=True
        ).exclude(pk=row.pk)
        for other in previous:
            other.is_default_collection = False
            other.save()
    row.save()
