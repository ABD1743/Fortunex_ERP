"""Opening master data from a workbook, against PostgreSQL. Invented companies only."""

from __future__ import annotations

from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from openpyxl import Workbook

from fortunex.modules.masters.models import BusinessTeamCustomer, Party, Season
from fortunex.platform.access import seed
from fortunex.platform.audit.models import AuditLog

pytestmark = pytest.mark.postgres

PARTIES = [
    ("Code", "Name", "Roles", "Country", "Status", "Scope", "Currency", "Owner", "Companies", "Related"),
    ("NSB", "North Star Jeans", "BRAND", "US", "ACTIVE", None, None, "NST", None, None),  # before its owner
    ("NST", "North Star Stores Inc.", "CUSTOMER", "US", "ACTIVE", None, "USD", None, "FX", None),
    ("RIV", "River Mills Ltd", "FACTORY", "BD", "ACTIVE", "DOMESTIC", "USD", None, None, "Yes"),
    ("OLD", "Old Harbour Trading", "CUSTOMER", "US", "DRAFT", None, None, None, None, None),
]
SHEETS = {
    "Parties": PARTIES,
    "Addresses": [
        ("Party", "Type", "Line 1", "City", "Country", "Postal code"),
        ("NST", "BILLING", "1 Main Square", "Austin", "US", 73301.0),
    ],
    "Contacts": [("Party", "Name", "Email", "Primary"), ("NST", "A Person", "a@northstar.example", "Yes")],
    "Seasons": [("Code", "Name", "Type", "Year", "Buyer"), ("S1-26", "Season 1", "BUYER_CYCLE", 2026, "NST")],
    "Teams": [("Team", "Buyer"), ("RANI", "NST")],
    "Read me": [("Other sheets are ignored",)],
}


@pytest.fixture
def load(tenant, tmp_path):
    seed.seed_standard_access(tenant["group"].pk)

    def run(*args, out: StringIO | None = None, **changed) -> str:
        book = Workbook()
        for title, rows in {**SHEETS, **changed}.items():
            sheet = book.create_sheet(title)
            for row in rows:
                sheet.append(row)
        path = tmp_path / "masters.xlsx"
        book.save(path)
        out = out or StringIO()
        call_command(
            "import_opening_masters", str(path), "--email", tenant["user"].email, "--reason", "Old ERP",
            *args, stdout=out,
        )  # fmt: skip
        return out.getvalue()

    return run


def test_nothing_is_saved_without_apply(load):
    assert "Parties    4 new" in load()
    assert not Party.objects.exists()


def test_a_workbook_is_entered_once_and_audited(load, tenant):
    load("--apply")
    buyer = Party.objects.get(code="NST")
    assert (buyer.status, buyer.approved_by, buyer.created_by_id) == ("ACTIVE", None, tenant["user"].pk)
    assert buyer.status_reason == "Opening data: Old ERP"
    assert buyer.companies.count() == 1
    assert buyer.addresses.get().postal_code == "73301"
    assert buyer.contacts.get().is_primary
    assert Party.objects.get(code="NSB").parent_party == buyer
    assert Party.objects.get(code="RIV").factory_profile.capabilities == []
    assert Party.objects.get(code="OLD").status == "DRAFT"  # still needs the Commercial Head
    assert Season.objects.get().buyer == buyer
    assert BusinessTeamCustomer.objects.get().business_team.code == "RANI"
    assert AuditLog.objects.filter(action="OPENING_DATA").count() == 3

    buyer.name = "North Star Stores Inc"
    buyer.status = "ON_HOLD"
    buyer.save()
    assert "Parties    0 new, 4 already there" in load("--apply")
    buyer.refresh_from_db()
    assert buyer.status == "ON_HOLD"  # the ERP is the master from now on
    assert buyer.addresses.count() == 1


@pytest.mark.parametrize(
    ("changed", "message"),
    [
        ({"Parties": [*PARTIES, ("NST", "Another Company", "CUSTOMER", "US", "ACTIVE")]}, "already North"),
        (
            {"Parties": [*PARTIES, ("XY", "Xy", "BRAND", "US", "ACTIVE", "", "", "OLD")]},
            "OLD is not active",
        ),
        ({"Parties": [*PARTIES, ("XY", "No Country Ltd", "FACTORY", "", "ACTIVE")]}, "Choose a country"),
        ({"Parties": [*PARTIES, ("XY", "Approved Ltd", "FACTORY", "BD", "BLOCKED")]}, "ACTIVE or DRAFT"),
        ({"Teams": [("Team", "Buyer"), ("RANI", "RIV")]}, "RIV is not a buyer"),
        ({"Seasons": [("Code", "Name", "Type", "Year"), ("S1", "Season 1", "YEAR", "?")]}, "whole number"),
    ],
)
def test_one_wrong_row_stops_the_whole_workbook(load, changed, message):
    out = StringIO()
    with pytest.raises(CommandError, match="Nothing was saved"):
        load("--apply", out=out, **changed)
    assert message in out.getvalue()
    assert not Party.objects.exists()


def test_unknown_columns_are_refused(load):
    with pytest.raises(CommandError, match="unknown column"):
        load(Teams=[("Team", "Buyer", "Salary"), ("RANI", "NST", 1)])


def test_look_alikes_are_shown(load):
    rows = [*PARTIES, ("NSX", "North Star Stores LLC", "CUSTOMER", "US", "DRAFT")]
    assert "CHECK  NSX North Star Stores LLC looks like NST" in load(Parties=rows)
