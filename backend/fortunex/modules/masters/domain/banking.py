"""Bank details of the group's own companies (framework-free): formats, masking and the layout of
the bank-details workbook people keep."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from fortunex.modules.masters.domain.rules import name_key
from fortunex.shared_kernel.domain.errors import ValidationFailed


class BankPurpose(StrEnum):
    COLLECTION = "COLLECTION"  # buyers pay into it; printed on invoices
    PAYMENT = "PAYMENT"  # the company pays from it
    BOTH = "BOTH"


SWIFT_SQL = r"^[A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?$"
MAX_ACCOUNT_NO = 34
MAX_MASKED = 12

_SWIFT = re.compile(SWIFT_SQL)
_ACCOUNT = re.compile(r"^[A-Z0-9][A-Z0-9 ./-]{2,39}$")
_IBAN = re.compile(r"^[A-Z]{2}\d{2}[A-Z0-9]{11,30}$")


def _fail(field: str, message: str) -> ValidationFailed:
    return ValidationFailed(details={field: [message]})


def _compact(value: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", value.upper())


def clean_swift(value: str) -> str:
    code = re.sub(r"\s", "", value or "").upper()
    if not _SWIFT.match(code):
        raise _fail("swift_code", "A SWIFT code has 8 or 11 characters, e.g. HSBCHKHHHKH.")
    return code


def bank_of(swift_code: str) -> str:
    """Bank and country part of a SWIFT code: the same for every branch. It is the bank's party code."""
    return swift_code[:8]


def country_of(swift_code: str) -> str:
    return swift_code[4:6]


def clean_account_no(value: str | None) -> str:
    """As the bank writes it (spaces and dashes kept); empty when there is none."""
    text = " ".join((value or "").upper().split())
    if not text:
        return ""
    if not _ACCOUNT.match(text) or not 4 <= len(_compact(text)) <= MAX_ACCOUNT_NO:
        raise _fail("account_no", "Use 4 to 34 letters and digits; spaces and dashes are fine.")
    return text


def clean_iban(value: str | None) -> str:
    text = re.sub(r"\s", "", value or "").upper()
    if not text:
        return ""
    if not _IBAN.match(text) or int("".join(str(int(c, 36)) for c in text[4:] + text[:4])) % 97 != 1:
        raise _fail("iban", "This IBAN is not correct. Check it against the bank's letter.")
    return text


def mask(number: str) -> str:
    """Enough to recognise an account, too little to use it. Short numbers show fewer characters."""
    compact = _compact(number)
    if not compact:
        return ""
    shown = 4 if len(compact) >= 8 else 2
    return "•••• " + compact[-shown:]


def same_number(a: str, b: str) -> bool:
    return bool(a) and _compact(a) == _compact(b)


def numbers_differ(account_no: str, iban: str) -> bool:
    """An IBAN contains the account number. When it does not, one of the two is probably wrong."""
    digits = re.sub(r"\D", "", account_no).lstrip("0")
    return bool(digits and iban) and digits not in iban


# --- the bank-details workbook ---------------------------------------------------------------------
@dataclass(slots=True)
class BankBlock:
    """One bank account as written in the workbook."""

    sheet: str
    bank_name: str = ""
    beneficiary: str = ""
    address: str = ""
    swift_code: str = ""
    account_no: str = ""
    iban: str = ""


#: Label of a line → field. The first match wins, so "Bank Address" is not a bank name.
_LABELS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(rf"^\s*(?:{pattern})[^:.\-]*[:.\-]+\s*(?P<value>.*)$", re.IGNORECASE | re.DOTALL), name)
    for pattern, name in (
        (r"name of bank|bank name", "bank_name"),
        (r"name of beneficiary|beneficiary(?: name)?|account name", "beneficiary"),
        (r"iban", "iban"),
        (r"swift|bic", "swift_code"),
        (r"(?:bank )?account (?:no|number)|a/c no", "account_no"),
        (r"(?:bank |branch )?address", "address"),
    )
)


def read_blocks(sheet: str, lines: Iterable[str]) -> list[BankBlock]:
    """Accounts of one sheet. ``lines`` are its filled cells in order; an empty line ends a block.

    Lines with a label ("Swift Code: …") go to their field. Of the others the first is the bank's
    name and the rest its address. A block without a SWIFT code and number is a heading.
    """
    blocks: list[BankBlock] = []
    current = BankBlock(sheet)
    for line in [*lines, ""]:
        text = " ".join(line.split())
        if text:
            _add(current, text)
            continue
        if current.swift_code or current.account_no or current.iban:
            blocks.append(current)
        current = BankBlock(sheet)
    return blocks


def _add(block: BankBlock, text: str) -> None:
    for pattern, name in _LABELS:
        match = pattern.match(text)
        if match:
            setattr(block, name, _strip_marks(match["value"], name))
            return
    if not block.bank_name:
        block.bank_name = text
    else:
        block.address = f"{block.address} {text}".strip()


def _strip_marks(value: str, name: str) -> str:
    # "ACCOUNT NO.: 123" and "ACCOUNT NO- 123": what is left of the label's own punctuation.
    return value.strip(" .:-") if name != "address" else value.strip(" :-")


def company_of_sheet(block: BankBlock, companies: Iterable[tuple[str, str]]) -> list[str]:
    """Codes of the companies (code, legal name) the block can belong to: by beneficiary, else by
    the company's name or code in the sheet title."""
    rows = list(companies)
    if block.beneficiary:
        wanted = name_key(block.beneficiary)
        found = [code for code, name in rows if name_key(name) == wanted]
        if found:
            return found
    title = f" {block.sheet.upper()} "
    return [c for c, name in rows if f" {c} " in title or f" {name_key(name)} " in title]
