"""Master data rules (framework-free): codes, names, duplicates keys, tax ids, statuses, seasons."""

from __future__ import annotations

from datetime import date

import pytest

from fortunex.modules.masters.domain import rules
from fortunex.modules.masters.domain.countries import COUNTRIES
from fortunex.modules.masters.domain.currencies import CURRENCIES
from fortunex.modules.masters.domain.rules import (
    BusinessScope,
    FactoryCapability,
    PartyRole,
    PartyStatus,
    SeasonType,
)
from fortunex.shared_kernel.domain.errors import InvalidStateTransition, ValidationFailed


@pytest.mark.parametrize(
    ("raw", "expected"), [("wal", "WAL"), (" aero ", "AERO"), ("SSL", "SSL"), ("WMCA", "WMCA"), ("A1", "A1")]
)
def test_codes_are_cleaned_to_capitals(raw, expected):
    assert rules.clean_code(raw) == expected


@pytest.mark.parametrize("raw", ["", "W", "WALMARTUS", "WA-L", "W L", "ÄB"])
def test_bad_codes_are_refused(raw):
    with pytest.raises(ValidationFailed) as err:
        rules.clean_code(raw)
    assert "code" in err.value.details


def test_names_are_normalised():
    assert rules.clean_name("  Catalyst   Creative\tGroup ") == "Catalyst Creative Group"


@pytest.mark.parametrize(
    ("raw", "why"),
    [
        ("", "Enter"),
        ("x", "Enter"),
        ("12345", "letters"),
        ("--", "letters"),
        ("702 SW 8th St, Bentonville", "address"),
        ("12/A, Road 5, Gulshan", "address"),
        ("A" * 201, "at most"),
    ],
)
def test_bad_names_are_refused(raw, why):
    with pytest.raises(ValidationFailed) as err:
        rules.clean_name(raw)
    assert why in err.value.details["name"][0]


def test_company_names_with_digits_are_fine():
    assert rules.clean_name("21st Century Apparel") == "21st Century Apparel"
    assert rules.clean_name("3M Bangladesh") == "3M Bangladesh"
    assert rules.clean_name("7 For All Mankind, LLC") == "7 For All Mankind, LLC"


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("Catalyst Creative Group, Inc.", "CATALYST CREATIVE GROUP"),
        ("Walmart Inc", "Walmart, Inc."),
        ("YKK Bangladesh Pte. Ltd.", "YKK Bangladesh PTE LTD"),
        ("Simba Fashions Limited", "Simba Fashions Ltd"),
        ("Société Générale S.A.", "Societe Generale"),
        ("Marks & Spencer PLC", "Marks and Spencer"),
    ],
)
def test_name_key_ignores_case_punctuation_and_legal_suffixes(a, b):
    assert rules.name_key(a) == rules.name_key(b)


def test_name_key_keeps_different_companies_apart():
    assert rules.name_key("Catalyst Brands") != rules.name_key("Catalyst Creative Group")


def test_roles_are_deduplicated_and_validated():
    assert rules.clean_roles(["customer", "BRAND", "CUSTOMER"]) == [PartyRole.CUSTOMER, PartyRole.BRAND]
    with pytest.raises(ValidationFailed):
        rules.clean_roles([])
    with pytest.raises(ValidationFailed):
        rules.clean_roles(["RETAILER"])


def test_domestic_scope_only_for_bangladesh():
    assert rules.check_scope("DOMESTIC", "BD") is BusinessScope.DOMESTIC
    assert rules.check_scope("INTERNATIONAL", "BD") is BusinessScope.INTERNATIONAL
    with pytest.raises(ValidationFailed):
        rules.check_scope("DOMESTIC", "US")
    with pytest.raises(ValidationFailed):
        rules.check_scope("LOCAL", "BD")


def test_tax_ids():
    assert rules.clean_tax_ids({"bin": " 000123456-0101 ", "vat": ""}) == {"BIN": "000123456-0101"}
    with pytest.raises(ValidationFailed):
        rules.clean_tax_ids({"SSN": "123456789"})
    with pytest.raises(ValidationFailed):
        rules.clean_tax_ids({"EIN": "12"})
    with pytest.raises(ValidationFailed):
        rules.clean_tax_ids({"VAT": "GB<script>"})


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (PartyStatus.ACTIVE, PartyStatus.ON_HOLD),
        (PartyStatus.ACTIVE, PartyStatus.BLOCKED),
        (PartyStatus.ON_HOLD, PartyStatus.ACTIVE),
        (PartyStatus.BLOCKED, PartyStatus.ACTIVE),
    ],
)
def test_allowed_manual_transitions(current, target):
    rules.check_manual_transition(current, target)


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (PartyStatus.DRAFT, PartyStatus.ACTIVE),
        (PartyStatus.PENDING_APPROVAL, PartyStatus.ACTIVE),
        (PartyStatus.MERGED, PartyStatus.ACTIVE),
        (PartyStatus.REJECTED, PartyStatus.ACTIVE),
        (PartyStatus.ACTIVE, PartyStatus.MERGED),
    ],
)
def test_refused_manual_transitions(current, target):
    with pytest.raises(InvalidStateTransition):
        rules.check_manual_transition(current, target)


def test_contacts():
    assert rules.clean_email(" Ravi@Example.COM ") == "ravi@example.com"
    assert rules.clean_email("") == ""
    with pytest.raises(ValidationFailed):
        rules.clean_email("ravi@")
    assert rules.clean_phone("+880 1711-000000") == "+880 1711-000000"
    with pytest.raises(ValidationFailed):
        rules.clean_phone("call me")


def test_profile_choices_and_ranges():
    assert rules.clean_choices(["knit", "KNIT", "sweater"], FactoryCapability, "capabilities") == [
        "KNIT",
        "SWEATER",
    ]
    with pytest.raises(ValidationFailed):
        rules.clean_choices(["SPACESUITS"], FactoryCapability, "capabilities")
    assert rules.check_range(None, "x", 1, 10) is None
    with pytest.raises(ValidationFailed):
        rules.check_range(0, "x", 1, 10)
    with pytest.raises(ValidationFailed):
        rules.check_period(date(2026, 5, 1), date(2026, 4, 30))
    rules.check_period(date(2026, 5, 1), None)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("s1-26", "S1-26"), ("C3A-25", "C3A-25"), ("HO25", "HO25"), ("fall 2026", "FALL-2026")],
)
def test_season_codes(raw, expected):
    assert rules.clean_season(raw, "Season", "BUYER_CYCLE", 2026).code == expected


def test_bad_seasons():
    with pytest.raises(ValidationFailed):
        rules.clean_season("-S1", "Season", "SPRING", 2026)
    with pytest.raises(ValidationFailed):
        rules.clean_season("S1-26", "Season", "MONSOON", 2026)
    with pytest.raises(ValidationFailed):
        rules.clean_season("S1-26", "Season", "SPRING", 1999)
    assert rules.clean_season("S1-26", " S1 2026 ", "SPRING", 2026).season_type is SeasonType.SPRING


def test_reference_data_is_well_formed():
    codes = [c for c, _ in COUNTRIES]
    assert len(codes) == len(set(codes)) > 240
    assert {"BD", "US", "HK", "AE", "IN", "CN", "MX", "CA"} <= set(codes)
    currencies = {c: active for c, _, _, _, active in CURRENCIES}
    assert len(currencies) == len(CURRENCIES)
    assert all(currencies[c] for c in ("USD", "HKD", "AED", "BDT", "INR", "CNY"))
    assert all(0 <= mu <= 4 for _, _, _, mu, _ in CURRENCIES)
