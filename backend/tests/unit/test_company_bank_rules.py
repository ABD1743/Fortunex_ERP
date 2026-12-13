"""Formats of bank details and the layout of the bank-details workbook (invented numbers only)."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from fortunex.modules.masters.domain import banking
from fortunex.shared_kernel.domain.errors import ValidationFailed
from fortunex.shared_kernel.infrastructure import field_crypto

IBAN = "GB82WEST12345698765432"  # the IBAN standard's own example


def test_swift_codes():
    assert banking.clean_swift(" hsbc hkhh hkh ") == "HSBCHKHHHKH"
    assert banking.bank_of("HSBCHKHHHKH") == "HSBCHKHH"
    assert banking.country_of("HSBCHKHHHKH") == "HK"
    for wrong in ("", "HSBC", "HSBCHKHHH", "1SBCHKHH"):
        with pytest.raises(ValidationFailed):
            banking.clean_swift(wrong)


def test_iban_check_digits():
    assert banking.clean_iban("gb82 west 1234 5698 7654 32") == IBAN
    assert banking.clean_iban("") == ""
    with pytest.raises(ValidationFailed):
        banking.clean_iban("GB82WEST12345698765423")


def test_account_numbers_keep_their_form_and_show_four_characters():
    assert banking.clean_account_no(" 012-345678-999 ") == "012-345678-999"
    assert banking.mask("012-345678-999") == "•••• 8999"
    assert banking.mask("12345") == "•••• 45"
    assert banking.mask("") == ""
    assert banking.same_number("012-345678-999", "012345678999")
    assert not banking.same_number("", "")
    for wrong in ("12", "12#45", "x" * 41):
        with pytest.raises(ValidationFailed):
            banking.clean_account_no(wrong)


def test_an_account_number_belongs_inside_its_iban():
    assert not banking.numbers_differ("00 98765432", IBAN)
    assert banking.numbers_differ("11112222", IBAN)
    assert not banking.numbers_differ("11112222", "")


def test_free_blocks_and_labelled_lines_are_read():
    free = [
        "ACME BANK DETAIL", "",
        "FIRST BANK, LIMITED", "2/F, ONE TOWER, 7 ANY STREET,", "KOWLOON, HONG KONG",
        "ACCOUNT NO- 00011122", "SWIFT ADDRESS/BIC: FRSTHKHH", "",
        "Second Bank", "Address: 10 Any Road, Hong Kong", "Swift Code:SCNDHKHHXXX", "A/C NO. 333444555",
    ]  # fmt: skip
    first, second = banking.read_blocks("ACME", free)
    assert first.bank_name == "FIRST BANK, LIMITED"
    assert first.address == "2/F, ONE TOWER, 7 ANY STREET, KOWLOON, HONG KONG"
    assert (first.account_no, first.swift_code) == ("00011122", "FRSTHKHH")
    assert (second.bank_name, second.address) == ("Second Bank", "10 Any Road, Hong Kong")
    assert (second.account_no, second.swift_code) == ("333444555", "SCNDHKHHXXX")

    (labelled,) = banking.read_blocks(
        "DTL",
        [
            "Name of Bank: Third Bank PSC", "Name of Beneficiary: Acme Fabric and Trading Co. L.L.C",
            "Bank Address: Plot no. 03, 45, Any st.", "SWIFT/BIC Code: THRDAEAD",
            f"IBAN (if applicable):{IBAN}", "Bank Account Number: 012-345678-999",
        ],
    )  # fmt: skip
    assert labelled.bank_name == "Third Bank PSC"
    assert labelled.address == "Plot no. 03, 45, Any st."
    assert (labelled.swift_code, labelled.iban, labelled.account_no) == ("THRDAEAD", IBAN, "012-345678-999")


def test_company_of_a_sheet():
    companies = [("AC", "Acme Limited"), ("AF", "Acme Fabric & Trading Co. LLC"), ("RG", "R Group Limited")]
    block = banking.BankBlock
    assert banking.company_of_sheet(block("R GROUP BANK DETAIL"), companies) == ["RG"]
    assert banking.company_of_sheet(block("Bank of ac"), companies) == ["AC"]
    by_name = block("ACME BANK", beneficiary="Acme Fabric and Trading Co. L.L.C")
    assert banking.company_of_sheet(by_name, companies) == ["AF"]
    assert banking.company_of_sheet(block("Sheet1"), companies) == []


def test_columns_are_encrypted_and_keys_can_rotate(settings):
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    settings.FORTUNEX = {**settings.FORTUNEX, "FIELD_ENCRYPTION_KEYS": [old]}
    stored = field_crypto.encrypt("012-345678-999")
    assert b"345678" not in stored
    settings.FORTUNEX = {**settings.FORTUNEX, "FIELD_ENCRYPTION_KEYS": [new, old]}
    assert field_crypto.decrypt(memoryview(stored)) == "012-345678-999"
    for keys in ([new], [], ["not-a-key"]):
        settings.FORTUNEX = {**settings.FORTUNEX, "FIELD_ENCRYPTION_KEYS": keys}
        with pytest.raises(field_crypto.FieldEncryptionUnavailable):
            field_crypto.decrypt(stored)
