"""Master data against PostgreSQL: parties and their lifecycle, duplicates, profiles, seasons,
currencies and rates, row-level security and the API."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction

from fortunex.modules.masters import public, services
from fortunex.modules.masters.domain.rules import PartyStatus
from fortunex.modules.masters.models import Currency, ExchangeRate, Party, PartyAddress, Season
from fortunex.platform.approvals.domain.rules import Decision
from fortunex.platform.approvals.models import ApprovalRequest
from fortunex.platform.approvals.policies import PolicySpec, create_policy
from fortunex.platform.audit.models import AuditLog
from fortunex.platform.tenancy.models import Company, TenantGroup
from fortunex.shared_kernel.application import authorization
from fortunex.shared_kernel.application.context import use_context
from fortunex.shared_kernel.domain.errors import (
    BusinessRuleViolation,
    ConcurrencyConflict,
    InvalidStateTransition,
    NotFound,
    ValidationFailed,
)
from tests.integration.approvals_support import ctx, decide, user_step


def party_input(
    code="WAL", name="Walmart Inc.", roles=("CUSTOMER",), country="US", **extra
) -> services.PartyInput:
    return services.PartyInput(code=code, name=name, roles=list(roles), country_code=country, **extra)


@pytest.fixture
def as_user(tenant):
    def run(fn, *args, user=None, **kwargs):
        with use_context(ctx(tenant, user or tenant["user"])):
            return fn(*args, **kwargs)

    return run


@pytest.fixture
def party_policy(tenant, people, dhaka):
    return create_policy(
        tenant["group"].pk,
        PolicySpec(
            code="PARTY",
            name="New party",
            doc_type="PARTY",
            calendar_location_id=dhaka.pk,
            steps=[user_step(1, people["bh"])],
        ),
    )


def make_active(as_user, tenant, people, data: services.PartyInput, **kwargs) -> Party:
    party = as_user(services.create_party, data, **kwargs)
    party = as_user(services.submit_party, party.pk, party.row_version)
    request = ApprovalRequest.objects.get(subject_id=party.pk, status="PENDING")
    decide(tenant, people["bh"], request)
    return Party.objects.get(pk=party.pk)


# --- reference data --------------------------------------------------------------------------------
def test_reference_data_is_seeded(db):
    assert Currency.objects.filter(code="USD", is_active=True, minor_units=2).exists()
    assert Currency.objects.get(code="JPY").minor_units == 0
    from fortunex.modules.masters.models import Country

    assert Country.objects.get(code="BD").name == "Bangladesh"


# --- create and validate ---------------------------------------------------------------------------
def test_create_buyer_as_draft_with_roles_companies_and_audit(tenant, as_user):
    party = as_user(
        services.create_party,
        party_input(
            code="wal",
            name="  Walmart   Inc. ",
            tax_ids={"ein": "71-0415188"},
            default_currency="usd",
            company_ids=[tenant["fx"].pk],
        ),
    )
    assert party.code == "WAL"
    assert party.name == "Walmart Inc."
    assert party.name_key == "WALMART"
    assert party.status == PartyStatus.DRAFT
    assert services.role_codes(party) == ["CUSTOMER"]
    assert party.tax_ids == {"EIN": "71-0415188"}
    assert party.default_currency_id == "USD"
    assert [c.company_id for c in party.companies.all()] == [tenant["fx"].pk]
    assert party.created_by_id == tenant["user"].pk
    assert AuditLog.objects.filter(entity_id=str(party.pk), action="CREATE").exists()


def test_factory_and_supplier_get_profiles(as_user):
    factory = as_user(services.create_party, party_input("SSL", "Square Sweaters Ltd", ("FACTORY",), "BD"))
    supplier = as_user(
        services.create_party, party_input("YKK", "YKK Bangladesh", ("MATERIAL_SUPPLIER",), "BD")
    )
    assert factory.factory_profile.capabilities == []
    assert supplier.supplier_profile.material_categories == []


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"code": "W"}, "code"),
        ({"name": "12 Main Road, Dhaka"}, "name"),
        ({"country_code": "XX"}, "country_code"),
        ({"default_currency": "JPY"}, "default_currency"),  # exists but inactive
        ({"default_currency": "ZZZ"}, "default_currency"),
        ({"business_scope": "DOMESTIC"}, "business_scope"),  # US party
        ({"tax_ids": {"SSN": "123"}}, "tax_ids"),
    ],
)
def test_invalid_party_is_refused(as_user, change, field):
    data = party_input()
    for key, value in change.items():
        setattr(data, key, value)
    with pytest.raises(ValidationFailed) as err:
        as_user(services.create_party, data)
    assert field in err.value.details
    assert not Party.objects.exists()


def test_codes_are_never_reused_even_after_rejection(tenant, as_user, people, party_policy):
    party = as_user(services.create_party, party_input())
    party = as_user(services.submit_party, party.pk, party.row_version)
    decide(
        tenant, people["bh"], ApprovalRequest.objects.get(subject_id=party.pk), Decision.REJECT, comment="Dup"
    )
    assert Party.objects.get(pk=party.pk).status == PartyStatus.REJECTED
    with pytest.raises(ValidationFailed) as err:
        as_user(services.create_party, party_input(name="Wal-Mart Canada", country="CA"))
    assert "never reused" in err.value.details["code"][0]


def test_database_enforces_code_and_merge_rules(tenant):
    group = tenant["group"]
    with pytest.raises(IntegrityError), transaction.atomic():
        Party.objects.create(group=group, code="wal", name="x", name_key="X", country_id="US")
    with pytest.raises(IntegrityError), transaction.atomic():
        Party.objects.create(group=group, code="AB", name="x", name_key="X", country_id="US", status="MERGED")
    with pytest.raises(IntegrityError), transaction.atomic():
        Party.objects.create(
            group=group, code="AB", name="x", name_key="X", country_id="US", business_scope="DOMESTIC"
        )


# --- duplicates ------------------------------------------------------------------------------------
def test_duplicate_names_are_caught_and_can_be_confirmed(tenant, as_user):
    first = as_user(services.create_party, party_input("CCG", "Catalyst Creative Group, Inc."))
    with pytest.raises(BusinessRuleViolation) as err:
        as_user(services.create_party, party_input("CCG2", "CATALYST CREATIVE GROUP"))
    assert err.value.code == "party_possible_duplicate"
    assert err.value.details["duplicates"] == ["CCG — Catalyst Creative Group, Inc. (DRAFT)"]

    similar = as_user(services.similar_parties, "Catalyst Creative Grp")
    assert [(m.party.code, m.reason) for m in similar] == [("CCG", "SIMILAR_NAME")]
    assert as_user(services.similar_parties, "Lucky Brand") == []

    # A different company with a close name is created once the user confirms it.
    assert as_user(services.similar_parties, "Catalyst Brands") == []
    second = as_user(
        services.create_party, party_input("CCGC", "Catalyst Creative Grp Canada"), confirm_not_duplicate=True
    )
    assert second.code == "CCGC"
    confirmed = AuditLog.objects.filter(action="CONFIRM_NOT_DUPLICATE", entity_id=str(second.pk)).first()
    assert confirmed is not None
    assert confirmed.changes["similar_to"] == ["CCG"]
    assert first.pk != second.pk


def test_shared_tax_id_is_a_duplicate(as_user):
    as_user(
        services.create_party,
        party_input("AKH", "Akh Group", ("FACTORY",), "BD", tax_ids={"BIN": "000111222"}),
    )
    with pytest.raises(BusinessRuleViolation):
        as_user(
            services.create_party,
            party_input("AKHE", "AKH Eco Apparels", ("FACTORY",), "BD", tax_ids={"BIN": "000111222"}),
        )
    matches = as_user(services.similar_parties, "", {"BIN": "000111222"})
    assert [m.reason for m in matches] == ["TAX_ID"]


# --- lifecycle -------------------------------------------------------------------------------------
def test_approval_activates_the_party(tenant, as_user, people, party_policy):
    party = as_user(services.create_party, party_input())
    party = as_user(services.submit_party, party.pk, party.row_version)
    assert party.status == PartyStatus.PENDING_APPROVAL
    request = ApprovalRequest.objects.get(subject_id=party.pk)
    assert (request.doc_type, request.subject_type, request.subject_ref) == ("PARTY", "masters.party", "WAL")

    with pytest.raises(InvalidStateTransition):
        as_user(services.update_party, party.pk, party.row_version, {"name": "Walmart Stores"})

    decide(tenant, people["bh"], request)
    party.refresh_from_db()
    assert party.status == PartyStatus.ACTIVE
    assert party.approved_by_id == people["bh"].pk
    assert party.approved_at is not None
    assert as_user(public.require_active_party, party.pk, role="CUSTOMER").code == "WAL"


def test_returned_party_goes_back_to_draft(tenant, as_user, people, party_policy):
    party = as_user(services.create_party, party_input())
    party = as_user(services.submit_party, party.pk, party.row_version)
    decide(
        tenant,
        people["bh"],
        ApprovalRequest.objects.get(subject_id=party.pk),
        Decision.RETURN,
        comment="Add tax id",
    )
    party.refresh_from_db()
    assert party.status == PartyStatus.DRAFT
    assert party.status_reason == "Returned for changes"


def test_code_is_frozen_after_approval(tenant, as_user, people, party_policy):
    party = make_active(as_user, tenant, people, party_input())
    with pytest.raises(BusinessRuleViolation):
        as_user(services.update_party, party.pk, party.row_version, {"code": "WMT"})
    updated = as_user(services.update_party, party.pk, party.row_version, {"short_name": "Walmart"})
    assert updated.short_name == "Walmart"
    with pytest.raises(ConcurrencyConflict):
        as_user(services.update_party, party.pk, party.row_version, {"short_name": "WM"})


def test_hold_block_and_reactivate(tenant, as_user, people, party_policy):
    party = make_active(as_user, tenant, people, party_input())
    with pytest.raises(ValidationFailed):
        as_user(services.change_status, party.pk, party.row_version, "ON_HOLD", "")
    party = as_user(services.change_status, party.pk, party.row_version, "ON_HOLD", "Unpaid invoices")
    assert party.status == PartyStatus.ON_HOLD
    with pytest.raises(BusinessRuleViolation):
        as_user(public.require_active_party, party.pk)
    party = as_user(services.change_status, party.pk, party.row_version, "ACTIVE", "")
    assert party.status == PartyStatus.ACTIVE


def test_draft_cannot_be_put_on_hold(as_user):
    party = as_user(services.create_party, party_input())
    with pytest.raises(InvalidStateTransition):
        as_user(services.change_status, party.pk, party.row_version, "ON_HOLD", "x")


def test_merge_keeps_history(tenant, as_user, people, party_policy):
    keep = make_active(as_user, tenant, people, party_input("WAL", "Walmart Inc."))
    dup = make_active(
        as_user, tenant, people, party_input("WMUS", "Walmart USA", country="US"), confirm_not_duplicate=True
    )
    merged = as_user(services.merge_party, dup.pk, dup.row_version, keep.pk, "Same company (X5)")
    assert merged.status == PartyStatus.MERGED
    assert merged.merged_into_id == keep.pk
    with pytest.raises(BusinessRuleViolation):
        as_user(public.require_active_party, dup.pk)
    keep.refresh_from_db()
    with pytest.raises(InvalidStateTransition):
        as_user(services.merge_party, dup.pk, merged.row_version, keep.pk, "again")


# --- brands ----------------------------------------------------------------------------------------
def test_brand_needs_a_customer_owner_and_no_loops(tenant, as_user, people, party_policy):
    with pytest.raises(ValidationFailed) as err:
        as_user(services.create_party, party_input("NB", "No Boundaries", ("BRAND",)))
    assert "owner" in err.value.details["parent_party_id"][0]

    factory = as_user(services.create_party, party_input("SSL", "Square Sweaters", ("FACTORY",), "BD"))
    with pytest.raises(ValidationFailed):
        as_user(
            services.create_party, party_input("NB", "No Boundaries", ("BRAND",), parent_party_id=factory.pk)
        )

    owner = make_active(as_user, tenant, people, party_input("CCG", "Catalyst Creative Group"))
    brand = as_user(
        services.create_party, party_input("NB", "No Boundaries", ("BRAND",), parent_party_id=owner.pk)
    )
    assert brand.parent_party_id == owner.pk
    owner.refresh_from_db()
    with pytest.raises(ValidationFailed) as err:
        as_user(services.update_party, owner.pk, owner.row_version, {"parent_party_id": brand.pk})
    assert "loop" in err.value.details["parent_party_id"][0]
    with pytest.raises(BusinessRuleViolation):
        as_user(services.update_party, owner.pk, owner.row_version, {"roles": ["FACTORY"]})


# --- profiles, addresses, contacts -----------------------------------------------------------------
def test_factory_profile_and_certificates(as_user):
    factory = as_user(services.create_party, party_input("SSL", "Square Sweaters", ("FACTORY",), "BD"))
    profile = as_user(
        services.set_factory_profile,
        factory.pk,
        services.FactoryProfileInput(
            capabilities=["sweater", "KNIT"], monthly_capacity_pcs=250_000, sewing_lines=40
        ),
    )
    assert profile.capabilities == ["SWEATER", "KNIT"]
    with pytest.raises(ValidationFailed):
        as_user(
            services.set_factory_profile, factory.pk, services.FactoryProfileInput(monthly_capacity_pcs=0)
        )

    cert = as_user(
        services.add_certification,
        factory.pk,
        services.CertificationInput("WRAP", "W-1", valid_from=date(2026, 1, 1), valid_until=date(2027, 1, 1)),
    )
    with pytest.raises(ValidationFailed):
        as_user(services.add_certification, factory.pk, services.CertificationInput("WRAP", "W-1"))
    with pytest.raises(ValidationFailed):
        as_user(
            services.update_certification,
            factory.pk,
            cert.pk,
            cert.row_version,
            services.CertificationInput(
                "WRAP", "W-1", valid_from=date(2026, 1, 1), valid_until=date(2025, 1, 1)
            ),
        )

    buyer = as_user(services.create_party, party_input())
    with pytest.raises(BusinessRuleViolation):
        as_user(services.set_factory_profile, buyer.pk, services.FactoryProfileInput())


def test_supplier_profile(as_user):
    supplier = as_user(
        services.create_party, party_input("YKK", "YKK Bangladesh", ("MATERIAL_SUPPLIER",), "BD")
    )
    profile = as_user(
        services.set_supplier_profile,
        supplier.pk,
        services.SupplierProfileInput(material_categories=["ZIPPER", "trims"], lead_time_days=21),
    )
    assert profile.material_categories == ["ZIPPER", "TRIMS"]
    with pytest.raises(ValidationFailed):
        as_user(services.set_supplier_profile, supplier.pk, services.SupplierProfileInput(lead_time_days=400))


def test_one_default_address_per_type_and_one_primary_contact(as_user):
    party = as_user(services.create_party, party_input())
    first = as_user(
        services.add_address,
        party.pk,
        services.AddressInput("WAREHOUSE_DC", "702 SW 8th St", "Bentonville", "US", label="DC 6094"),
    )
    assert first.is_default  # first of its type
    second = as_user(
        services.add_address,
        party.pk,
        services.AddressInput("WAREHOUSE_DC", "1 DC Way", "Brookhaven", "US", is_default=True),
    )
    first.refresh_from_db()
    assert second.is_default
    assert not first.is_default
    assert PartyAddress.objects.filter(party=party, is_default=True).count() == 1
    with pytest.raises(ValidationFailed):
        as_user(services.add_address, party.pk, services.AddressInput("BILLING", " ", "X", "US"))

    a = as_user(
        services.add_contact,
        party.pk,
        services.ContactInput("Ravi", email="ravi@example.com", is_primary=True),
    )
    b = as_user(
        services.add_contact,
        party.pk,
        services.ContactInput("Reema", email="reema@example.com", is_primary=True),
    )
    a.refresh_from_db()
    assert b.is_primary
    assert not a.is_primary
    with pytest.raises(ValidationFailed):
        as_user(services.add_contact, party.pk, services.ContactInput("Docs", receives_documents=True))
    as_user(services.delete_contact, party.pk, a.pk)
    with pytest.raises(NotFound):
        as_user(services.delete_contact, party.pk, a.pk)


# --- seasons ---------------------------------------------------------------------------------------
def test_seasons_with_buyer_calendars(tenant, as_user, people, party_policy):
    buyer = make_active(as_user, tenant, people, party_input("CAT", "Catalyst Brands"))
    season = as_user(
        services.create_season,
        services.SeasonInput("c3a-25", "Catalyst cycle 3A 2025", "BUYER_CYCLE", 2025, buyer_id=buyer.pk),
    )
    assert season.code == "C3A-25"
    assert season.buyer_id == buyer.pk
    with pytest.raises(ValidationFailed):
        as_user(services.create_season, services.SeasonInput("C3A-25", "Again", "BUYER_CYCLE", 2025))
    with pytest.raises(ValidationFailed):
        as_user(
            services.create_season,
            services.SeasonInput(
                "SS26", "SS 26", "SPRING", 2026, start_date=date(2026, 3, 1), end_date=date(2026, 1, 1)
            ),
        )
    draft = as_user(services.create_party, party_input("TD", "Tom Dixon"))
    with pytest.raises(ValidationFailed):
        as_user(
            services.create_season, services.SeasonInput("TD-26", "TD 26", "YEAR", 2026, buyer_id=draft.pk)
        )
    assert [s.code for s in as_user(services.seasons, year=2025)] == ["C3A-25"]
    assert as_user(public.require_season, season.pk).code == "C3A-25"

    updated = as_user(
        services.update_season,
        season.pk,
        season.row_version,
        services.SeasonInput("C3A-25", "Cycle 3A", "BUYER_CYCLE", 2025, buyer_id=buyer.pk, is_active=False),
    )
    assert updated.name == "Cycle 3A"
    assert not updated.is_active
    with pytest.raises(NotFound):
        as_user(public.require_season, season.pk)
    buyer.refresh_from_db()
    with pytest.raises(BusinessRuleViolation):  # the buyer has a calendar, so it stays a customer
        as_user(services.update_party, buyer.pk, buyer.row_version, {"roles": ["END_CUSTOMER"]})


# --- currencies and rates --------------------------------------------------------------------------
def test_exchange_rates(as_user):
    as_user(
        services.add_exchange_rate, services.RateInput("USD", "BDT", date(2026, 12, 1), Decimal("121.50"))
    )
    as_user(
        services.add_exchange_rate, services.RateInput("USD", "BDT", date(2026, 12, 8), Decimal("122.00"))
    )
    with pytest.raises(BusinessRuleViolation):
        as_user(services.add_exchange_rate, services.RateInput("USD", "BDT", date(2026, 12, 8), Decimal("1")))
    with pytest.raises(ValidationFailed):
        as_user(services.add_exchange_rate, services.RateInput("USD", "USD", date(2026, 12, 8), Decimal("1")))
    with pytest.raises(ValidationFailed):
        as_user(
            services.add_exchange_rate, services.RateInput("USD", "JPY", date(2026, 12, 8), Decimal("150"))
        )
    with pytest.raises(ValidationFailed):
        as_user(services.add_exchange_rate, services.RateInput("USD", "BDT", date(2026, 12, 9), Decimal("0")))

    assert as_user(public.rate_on, "usd", "bdt", date(2026, 12, 5)) == Decimal("121.50")
    assert as_user(public.rate_on, "USD", "BDT", date(2026, 12, 31)) == Decimal("122.00")
    assert as_user(public.rate_on, "BDT", "USD", date(2026, 12, 31)) == Decimal("0.00819672")
    assert as_user(public.rate_on, "USD", "BDT", date(2026, 11, 30)) is None
    assert as_user(public.rate_on, "USD", "USD", date(2026, 11, 30)) == Decimal(1)


def test_functional_currency_cannot_be_switched_off(as_user):
    usd = Currency.objects.get(code="USD")
    with pytest.raises(BusinessRuleViolation):
        as_user(services.update_currency, "USD", usd.row_version, name=None, symbol=None, is_active=False)
    jpy = Currency.objects.get(code="JPY")
    jpy = as_user(services.update_currency, "JPY", jpy.row_version, name=None, symbol=None, is_active=True)
    assert jpy.is_active


# --- isolation -------------------------------------------------------------------------------------
def test_row_level_security_hides_other_groups(tenant, as_user, as_app_role):
    party = as_user(services.create_party, party_input())
    as_user(services.add_exchange_rate, services.RateInput("USD", "BDT", date(2026, 12, 1), Decimal("121.5")))
    other = TenantGroup.objects.create(code="OTHER", name="Other group")
    Company.objects.create(group=other, code="OT", legal_name="Other", doc_prefix="OT", country_code="US")
    stranger = ctx(tenant, tenant["user"])
    from dataclasses import replace

    stranger = replace(stranger, group_id=other.pk, company_ids=(), active_company_id=None)
    with as_app_role(stranger):
        assert not Party.objects.filter(pk=party.pk).exists()
        assert not ExchangeRate.objects.exists()
        assert Currency.objects.filter(code="USD").exists()  # global, readable
        with pytest.raises(NotFound):
            services.get_party(party.pk)
    with as_app_role(ctx(tenant, tenant["user"])):
        assert Party.objects.filter(pk=party.pk).exists()
        assert Season.objects.count() == 0


def test_country_is_read_only_for_the_application(tenant, as_app_role):
    from django.db import ProgrammingError

    from fortunex.modules.masters.models import Country

    with as_app_role(ctx(tenant, tenant["user"])):
        assert Country.objects.filter(code="BD").update(name="Elsewhere") == 0  # no UPDATE policy
        with pytest.raises(ProgrammingError), transaction.atomic():
            Country.objects.create(code="ZZ", name="Nowhere")
    assert Country.objects.get(code="BD").name == "Bangladesh"


# --- API -------------------------------------------------------------------------------------------
class AllowAll:
    def has_permission(self, ctx, permission, *, company_id=None) -> bool:
        return True


@pytest.fixture
def allow_all():
    authorization.set_permission_checker(AllowAll())
    yield
    authorization.set_permission_checker(authorization.DenyAllChecker())


def test_api_reads_are_open_but_writes_need_permission(tenant, api):
    client = api(tenant["user"])
    assert client.get("/api/v1/masters/parties?role=CUSTOMER").status_code == 200
    assert client.get("/api/v1/masters/currencies?active=true").status_code == 200
    reply = client.post("/api/v1/masters/parties", {"code": "WAL"}, format="json")
    assert reply.status_code == 403


def test_api_party_lifecycle(tenant, api, allow_all, people, party_policy):
    client = api(tenant["user"])
    body = {
        "code": "wal",
        "name": "Walmart Inc.",
        "roles": ["CUSTOMER"],
        "country_code": "us",
        "default_currency": "USD",
    }
    reply = client.post("/api/v1/masters/parties", body, format="json")
    assert reply.status_code == 201, reply.content
    party = reply.json()
    assert party["code"] == "WAL"
    assert party["status"] == "DRAFT"
    assert party["roles"] == ["CUSTOMER"]

    dup = client.post("/api/v1/masters/parties", {**body, "code": "WMT", "name": "WALMART"}, format="json")
    assert dup.status_code == 422
    assert dup.json()["code"] == "party_possible_duplicate"
    similar = client.get("/api/v1/masters/parties/similar", {"name": "Walmart"}).json()
    assert similar[0]["code"] == "WAL"

    bad = client.patch(f"/api/v1/masters/parties/{party['id']}", {"name": "x"}, format="json")
    assert bad.status_code == 400  # row_version missing

    reply = client.patch(
        f"/api/v1/masters/parties/{party['id']}",
        {"row_version": party["row_version"], "short_name": "Walmart"},
        format="json",
    )
    assert reply.status_code == 200
    assert reply.json()["short_name"] == "Walmart"
    party = reply.json()

    reply = client.post(
        f"/api/v1/masters/parties/{party['id']}/addresses",
        {
            "address_type": "BILLING",
            "line1": "702 SW 8th St",
            "city": "Bentonville",
            "country_code": "US",
            "label": "HQ",
        },
        format="json",
    )
    assert reply.status_code == 201
    assert reply.json()["label"] == "HQ"

    reply = client.post(
        f"/api/v1/masters/parties/{party['id']}/submit", {"row_version": party["row_version"]}, format="json"
    )
    assert reply.status_code == 200
    assert reply.json()["status"] == "PENDING_APPROVAL"

    listed = client.get("/api/v1/masters/parties", {"search": "walm"}).json()
    assert listed["count"] == 1
    assert listed["results"][0]["code"] == "WAL"
    detail = client.get(f"/api/v1/masters/parties/{party['id']}").json()
    assert detail["addresses"][0]["is_default"] is True


def test_api_seasons_and_rates(tenant, api, allow_all):
    client = api(tenant["user"])
    reply = client.post(
        "/api/v1/masters/seasons",
        {"code": "fall-2026", "name": "Fall 2026", "season_type": "FALL", "year": 2026},
        format="json",
    )
    assert reply.status_code == 201
    assert reply.json()["code"] == "FALL-2026"
    assert client.get("/api/v1/masters/seasons", {"year": 2026}).json()["count"] == 1

    reply = client.post(
        "/api/v1/masters/exchange-rates",
        {
            "from_currency": "usd",
            "to_currency": "bdt",
            "rate_date": "2026-12-01",
            "rate": "121.5",
            "source": "Bangladesh Bank",
        },
        format="json",
    )
    assert reply.status_code == 201, reply.content
    assert reply.json()["source"] == "Bangladesh Bank"
    rate_id = reply.json()["id"]
    assert client.delete(f"/api/v1/masters/exchange-rates/{rate_id}").status_code == 204
    assert client.get("/api/v1/masters/countries").json()[0]["code"]
