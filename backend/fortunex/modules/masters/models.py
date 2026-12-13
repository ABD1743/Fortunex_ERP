"""Master data tables (schema ``core``, database design §7.4; guide docs/modules/master-data.md).

Global reference data (no tenant column): ``core.country`` (read-only) and ``core.currency``.
Group-scoped masters: ``core.party`` with its roles, companies, addresses, contacts and the
factory / supplier profiles; ``core.season``; ``core.exchange_rate``.

Buyers, brands, suppliers and factories are roles of one party. Parties are never deleted and
their codes are never reused.
"""

from __future__ import annotations

from enum import StrEnum

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.db import models
from django.db.models import F, Q

from fortunex.modules.masters.domain.banking import MAX_MASKED, SWIFT_SQL, BankPurpose
from fortunex.modules.masters.domain.rules import (
    CODE_SQL,
    COUNTRY_SQL,
    CURRENCY_SQL,
    DOMESTIC_COUNTRY,
    MANUAL_TRANSITIONS,
    MAX_CAPACITY,
    MAX_LEAD_TIME_DAYS,
    MAX_NAME,
    MAX_YEAR,
    MIN_YEAR,
    SEASON_CODE_SQL,
    AddressType,
    BusinessScope,
    CertificationType,
    FactoryCapability,
    MaterialCategory,
    PartyRole,
    PartyStatus,
    RateType,
    SeasonType,
)
from fortunex.shared_kernel.infrastructure.models import (
    AIProvenanceMixin,
    BaseModel,
    CompanyScopedModel,
    GroupScopedModel,
    schema_table,
)


def _choices(enum: type[StrEnum]) -> list[tuple[str, str]]:
    return [(m.value, m.value.replace("_", " ").title()) for m in enum]


def _in(field: str, enum: type[StrEnum]) -> Q:
    return Q(**{f"{field}__in": [m.value for m in enum]})


ROLE_CHOICES = _choices(PartyRole)
PARTY_STATUS_CHOICES = _choices(PartyStatus)
SCOPE_CHOICES = _choices(BusinessScope)
ADDRESS_TYPE_CHOICES = _choices(AddressType)
CERTIFICATION_CHOICES = _choices(CertificationType)
SEASON_TYPE_CHOICES = _choices(SeasonType)
RATE_TYPE_CHOICES = _choices(RateType)
CAPABILITY_CHOICES = _choices(FactoryCapability)
MATERIAL_CHOICES = _choices(MaterialCategory)
BANK_PURPOSE_CHOICES = _choices(BankPurpose)
MANUAL_STATUS_CHOICES = [c for c in PARTY_STATUS_CHOICES if c[0] in MANUAL_TRANSITIONS]


# --- global reference data -------------------------------------------------------------------------
class Country(BaseModel):
    code = models.CharField(max_length=2, unique=True, help_text="ISO 3166-1 alpha-2")
    name = models.CharField(max_length=100)

    audit_enabled = False  # seeded by migration, read-only for the application

    class Meta:
        db_table = schema_table("core", "country")
        ordering = ("name",)
        constraints = [models.CheckConstraint(condition=Q(code__regex=COUNTRY_SQL), name="country_code_chk")]

    def __str__(self) -> str:
        return f"{self.code} — {self.name}"


class Currency(BaseModel):
    code = models.CharField(max_length=3, unique=True, help_text="ISO 4217")
    name = models.CharField(max_length=60)
    symbol = models.CharField(max_length=8, blank=True, default="")
    minor_units = models.PositiveSmallIntegerField(default=2)
    is_active = models.BooleanField(default=False)

    class Meta:
        db_table = schema_table("core", "currency")
        ordering = ("code",)
        constraints = [
            models.CheckConstraint(condition=Q(code__regex=CURRENCY_SQL), name="currency_code_chk"),
            models.CheckConstraint(condition=Q(minor_units__lte=4), name="currency_minor_units_chk"),
        ]

    def __str__(self) -> str:
        return self.code


# --- party -----------------------------------------------------------------------------------------
class Party(GroupScopedModel, AIProvenanceMixin):
    code = models.CharField(max_length=8, help_text="Stable short code used inside document numbers")
    name = models.CharField(max_length=MAX_NAME)
    name_key = models.CharField(max_length=MAX_NAME, help_text="Normalised name for duplicate checks")
    short_name = models.CharField(max_length=60, blank=True, default="")
    business_scope = models.CharField(
        max_length=15, choices=SCOPE_CHOICES, default=BusinessScope.INTERNATIONAL.value
    )
    country = models.ForeignKey(
        Country, to_field="code", db_column="country_code", on_delete=models.PROTECT, related_name="+"
    )
    tax_ids = models.JSONField(default=dict, blank=True, help_text='{"BIN": "…", "VAT": "…"}')
    default_currency = models.ForeignKey(
        Currency,
        to_field="code",
        db_column="default_currency",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    parent_party = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="children",
        help_text="Parent company, or the owner of a brand",
    )  # fmt: skip
    is_related_party = models.BooleanField(default=False, help_text="Sister concern, e.g. Simba Fashions")
    website = models.CharField(max_length=200, blank=True, default="")
    notes = models.CharField(max_length=1000, blank=True, default="")
    status = models.CharField(max_length=20, choices=PARTY_STATUS_CHOICES, default=PartyStatus.DRAFT.value)
    status_reason = models.CharField(max_length=300, blank=True, default="")
    merged_into = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="merged_parties"
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+",
        db_column="approved_by",
    )  # fmt: skip
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = schema_table("core", "party")
        ordering = ("code",)
        constraints = [
            models.UniqueConstraint(fields=["group", "code"], name="party_code_uq"),
            models.CheckConstraint(condition=Q(code__regex=CODE_SQL), name="party_code_chk"),
            models.CheckConstraint(condition=~Q(name__regex=r"^\s*$"), name="party_name_chk"),
            models.CheckConstraint(condition=_in("status", PartyStatus), name="party_status_chk"),
            models.CheckConstraint(condition=_in("business_scope", BusinessScope), name="party_scope_chk"),
            models.CheckConstraint(
                condition=~Q(business_scope=BusinessScope.DOMESTIC.value) | Q(country=DOMESTIC_COUNTRY),
                name="party_domestic_chk",
            ),
            models.CheckConstraint(
                condition=(Q(status=PartyStatus.MERGED.value) & Q(merged_into__isnull=False))
                | (~Q(status=PartyStatus.MERGED.value) & Q(merged_into__isnull=True)),
                name="party_merged_chk",
            ),
            models.CheckConstraint(
                condition=Q(merged_into__isnull=True) | ~Q(merged_into=F("id")), name="party_merge_self_chk"
            ),
            models.CheckConstraint(
                condition=Q(parent_party__isnull=True) | ~Q(parent_party=F("id")),
                name="party_parent_self_chk",
            ),
            models.CheckConstraint(
                condition=Q(approved_by__isnull=True, approved_at__isnull=True)
                | Q(approved_by__isnull=False, approved_at__isnull=False),
                name="party_approved_chk",
            ),
            *AIProvenanceMixin.Meta.constraints,
        ]
        indexes = [
            models.Index(fields=["group", "status"], name="party_status_ix"),
            models.Index(fields=["group", "name_key"], name="party_name_key_ix"),
            GinIndex(fields=["name"], opclasses=["gin_trgm_ops"], name="party_name_trgm"),
            models.Index(fields=["parent_party"], name="party_parent_ix"),
        ]

    def __str__(self) -> str:
        return f"{self.code} — {self.name}"


class PartyRoleAssignment(GroupScopedModel):
    party = models.ForeignKey(Party, on_delete=models.CASCADE, related_name="roles")
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)

    class Meta:
        db_table = schema_table("core", "party_role")
        ordering = ("role",)
        constraints = [
            models.UniqueConstraint(fields=["party", "role"], name="party_role_uq"),
            models.CheckConstraint(condition=_in("role", PartyRole), name="party_role_chk"),
        ]
        indexes = [models.Index(fields=["group", "role"], name="party_role_ix")]


class PartyCompany(GroupScopedModel):
    """The selling entities that deal with the party (FL, IG …)."""

    party = models.ForeignKey(Party, on_delete=models.CASCADE, related_name="companies")
    company = models.ForeignKey("tenancy.Company", on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = schema_table("core", "party_company")
        constraints = [models.UniqueConstraint(fields=["party", "company"], name="party_company_uq")]


class BusinessTeamCustomer(GroupScopedModel):
    """Which business teams serve a buyer. One buyer can have several (Walmart USA has three)."""

    business_team = models.ForeignKey("access.BusinessTeam", on_delete=models.PROTECT, related_name="+")
    party = models.ForeignKey(Party, on_delete=models.PROTECT, related_name="business_teams")
    company = models.ForeignKey(
        "tenancy.Company",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        help_text="Empty = for every company",
    )
    note = models.CharField(max_length=200, blank=True, default="")

    class Meta:
        db_table = schema_table("core", "business_team_customer")
        constraints = [
            models.UniqueConstraint(
                fields=["business_team", "party", "company"],
                name="business_team_customer_uq",
                nulls_distinct=False,
            )
        ]


class PartyAddress(GroupScopedModel):
    party = models.ForeignKey(Party, on_delete=models.CASCADE, related_name="addresses")
    address_type = models.CharField(max_length=15, choices=ADDRESS_TYPE_CHOICES)
    label = models.CharField(max_length=60, blank=True, default="", help_text="e.g. DC 6094 Bentonville")
    line1 = models.CharField(max_length=200)
    line2 = models.CharField(max_length=200, blank=True, default="")
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100, blank=True, default="")
    postal_code = models.CharField(max_length=20, blank=True, default="")
    country = models.ForeignKey(
        Country, to_field="code", db_column="country_code", on_delete=models.PROTECT, related_name="+"
    )
    is_default = models.BooleanField(default=False)

    class Meta:
        db_table = schema_table("core", "party_address")
        ordering = ("address_type", "-is_default", "city")
        constraints = [
            models.CheckConstraint(condition=_in("address_type", AddressType), name="party_address_type_chk"),
            models.CheckConstraint(
                condition=~Q(line1__regex=r"^\s*$") & ~Q(city__regex=r"^\s*$"),
                name="party_address_required_chk",
            ),
            models.UniqueConstraint(
                fields=["party", "address_type"],
                condition=Q(is_default=True),
                name="party_address_default_uq",
            ),
        ]


class PartyContact(GroupScopedModel):
    party = models.ForeignKey(Party, on_delete=models.CASCADE, related_name="contacts")
    name = models.CharField(max_length=120)
    job_title = models.CharField(max_length=100, blank=True, default="")
    email = models.EmailField(max_length=254, blank=True, default="")
    phone = models.CharField(max_length=30, blank=True, default="")
    receives_documents = models.BooleanField(
        default=False, help_text="Gets shipping and commercial documents"
    )
    is_primary = models.BooleanField(default=False)

    class Meta:
        db_table = schema_table("core", "party_contact")
        ordering = ("-is_primary", "name")
        constraints = [
            models.CheckConstraint(condition=~Q(name__regex=r"^\s*$"), name="party_contact_name_chk"),
            models.UniqueConstraint(
                fields=["party"], condition=Q(is_primary=True), name="party_contact_primary_uq"
            ),
        ]


# --- factory and supplier profiles -----------------------------------------------------------------
class FactoryProfile(GroupScopedModel):
    party = models.OneToOneField(Party, on_delete=models.CASCADE, related_name="factory_profile")
    capabilities = ArrayField(models.CharField(max_length=20), default=list, blank=True)
    monthly_capacity_pcs = models.PositiveIntegerField(null=True, blank=True)
    sewing_lines = models.PositiveSmallIntegerField(null=True, blank=True)
    employee_count = models.PositiveIntegerField(null=True, blank=True)
    notes = models.CharField(max_length=1000, blank=True, default="")

    class Meta:
        db_table = schema_table("core", "factory_profile")
        constraints = [
            models.CheckConstraint(
                condition=Q(capabilities__contained_by=[m.value for m in FactoryCapability]),
                name="factory_capabilities_chk",
            ),
            models.CheckConstraint(
                condition=Q(monthly_capacity_pcs__isnull=True)
                | Q(monthly_capacity_pcs__gte=1, monthly_capacity_pcs__lte=MAX_CAPACITY),
                name="factory_capacity_chk",
            ),
        ]


class FactoryCertification(GroupScopedModel):
    party = models.ForeignKey(Party, on_delete=models.CASCADE, related_name="certifications")
    cert_type = models.CharField(max_length=20, choices=CERTIFICATION_CHOICES)
    certificate_no = models.CharField(max_length=60, blank=True, default="")
    issued_by = models.CharField(max_length=100, blank=True, default="")
    valid_from = models.DateField(null=True, blank=True)
    valid_until = models.DateField(null=True, blank=True)

    class Meta:
        db_table = schema_table("core", "factory_certification")
        ordering = ("cert_type", "-valid_until")
        constraints = [
            models.CheckConstraint(
                condition=_in("cert_type", CertificationType), name="factory_cert_type_chk"
            ),
            models.CheckConstraint(
                condition=Q(valid_from__isnull=True)
                | Q(valid_until__isnull=True)
                | Q(valid_until__gte=F("valid_from")),
                name="factory_cert_period_chk",
            ),
            models.UniqueConstraint(fields=["party", "cert_type", "certificate_no"], name="factory_cert_uq"),
        ]
        indexes = [models.Index(fields=["group", "valid_until"], name="factory_cert_expiry_ix")]


class SupplierProfile(GroupScopedModel):
    party = models.OneToOneField(Party, on_delete=models.CASCADE, related_name="supplier_profile")
    material_categories = ArrayField(models.CharField(max_length=20), default=list, blank=True)
    lead_time_days = models.PositiveSmallIntegerField(null=True, blank=True)
    minimum_order = models.CharField(
        max_length=200, blank=True, default="", help_text="e.g. 3,000 m per colour"
    )
    notes = models.CharField(max_length=1000, blank=True, default="")

    class Meta:
        db_table = schema_table("core", "supplier_profile")
        constraints = [
            models.CheckConstraint(
                condition=Q(material_categories__contained_by=[m.value for m in MaterialCategory]),
                name="supplier_categories_chk",
            ),
            models.CheckConstraint(
                condition=Q(lead_time_days__isnull=True) | Q(lead_time_days__lte=MAX_LEAD_TIME_DAYS),
                name="supplier_lead_time_chk",
            ),
        ]


# --- season ----------------------------------------------------------------------------------------
class Season(GroupScopedModel):
    code = models.CharField(max_length=20, help_text="Buyer calendar code: S1-26, C3A-25, HO25, FALL-2026")
    name = models.CharField(max_length=100)
    season_type = models.CharField(max_length=15, choices=SEASON_TYPE_CHOICES)
    year = models.PositiveSmallIntegerField()
    buyer = models.ForeignKey(
        Party, on_delete=models.PROTECT, null=True, blank=True, related_name="seasons",
        help_text="Set for a buyer's own calendar",
    )  # fmt: skip
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    sequence = models.PositiveSmallIntegerField(default=0, help_text="Order within the year")
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = schema_table("core", "season")
        ordering = ("-year", "sequence", "code")
        constraints = [
            models.UniqueConstraint(fields=["group", "code"], name="season_code_uq"),
            models.CheckConstraint(condition=Q(code__regex=SEASON_CODE_SQL), name="season_code_chk"),
            models.CheckConstraint(condition=_in("season_type", SeasonType), name="season_type_chk"),
            models.CheckConstraint(
                condition=Q(year__gte=MIN_YEAR, year__lte=MAX_YEAR), name="season_year_chk"
            ),
            models.CheckConstraint(
                condition=Q(start_date__isnull=True)
                | Q(end_date__isnull=True)
                | Q(end_date__gte=F("start_date")),
                name="season_period_chk",
            ),
        ]
        indexes = [models.Index(fields=["group", "year"], name="season_year_ix")]

    def __str__(self) -> str:
        return self.code


# --- exchange rates --------------------------------------------------------------------------------
class ExchangeRate(GroupScopedModel):
    """1 ``from_currency`` = ``rate`` ``to_currency`` on ``rate_date``."""

    from_currency = models.ForeignKey(
        Currency, to_field="code", db_column="from_currency", on_delete=models.PROTECT, related_name="+"
    )
    to_currency = models.ForeignKey(
        Currency, to_field="code", db_column="to_currency", on_delete=models.PROTECT, related_name="+"
    )
    rate_date = models.DateField()
    rate_type = models.CharField(max_length=10, choices=RATE_TYPE_CHOICES, default=RateType.SPOT.value)
    rate = models.DecimalField(max_digits=20, decimal_places=8)
    source = models.CharField(max_length=60, blank=True, default="", help_text="e.g. Bangladesh Bank, HSBC")

    class Meta:
        db_table = schema_table("core", "exchange_rate")
        ordering = ("-rate_date", "from_currency", "to_currency")
        constraints = [
            models.UniqueConstraint(
                fields=["group", "from_currency", "to_currency", "rate_date", "rate_type"],
                name="exchange_rate_uq",
            ),
            models.CheckConstraint(condition=Q(rate__gt=0), name="exchange_rate_positive_chk"),
            models.CheckConstraint(
                condition=~Q(from_currency=F("to_currency")), name="exchange_rate_pair_chk"
            ),
            models.CheckConstraint(condition=_in("rate_type", RateType), name="exchange_rate_type_chk"),
        ]
        indexes = [
            models.Index(
                fields=["group", "from_currency", "to_currency", "rate_type", "-rate_date"],
                name="exchange_rate_lookup_ix",
            )
        ]


# --- bank accounts of the group's own companies ----------------------------------------------------
class CompanyBankAccount(CompanyScopedModel):
    """Where a selling entity is paid and pays from (printed on its invoices).

    Numbers are stored encrypted; only the masked form is readable without ``masters.view_bank_numbers``.
    Wrong bank details send money to a stranger, so a second person verifies them, and every change
    of them takes the verification away. Only verified, active accounts may go on a document.
    """

    audit_masked_fields = frozenset({"account_no_enc", "iban_enc"})

    bank = models.ForeignKey(
        Party, on_delete=models.PROTECT, related_name="+", db_column="bank_party_id", help_text="Role BANK"
    )
    beneficiary_name = models.CharField(max_length=MAX_NAME, help_text="Account holder as the bank writes it")
    branch_name = models.CharField(max_length=100, blank=True, default="")
    bank_address = models.CharField(max_length=300, blank=True, default="")
    swift_code = models.CharField(max_length=11)
    account_no_masked = models.CharField(max_length=MAX_MASKED, blank=True, default="", editable=False)
    account_no_enc = models.BinaryField(null=True)
    iban_masked = models.CharField(max_length=MAX_MASKED, blank=True, default="", editable=False)
    iban_enc = models.BinaryField(null=True)
    numbers_differ = models.BooleanField(
        default=False, editable=False, help_text="The IBAN does not contain the account number"
    )
    currency = models.ForeignKey(
        Currency, to_field="code", db_column="currency", on_delete=models.PROTECT, related_name="+",
        null=True, blank=True, help_text="One row per currency; empty = not stated by the bank details",
    )  # fmt: skip
    purpose = models.CharField(max_length=10, choices=BANK_PURPOSE_CHOICES, default=BankPurpose.BOTH.value)
    is_default_collection = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    details_changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+",
        db_column="details_changed_by", help_text="Who last entered the bank details",
    )  # fmt: skip
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True, blank=True,
        db_column="verified_by",
    )  # fmt: skip
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = schema_table("core", "company_bank_account")
        ordering = ("created_at",)
        constraints = [
            models.CheckConstraint(condition=Q(swift_code__regex=SWIFT_SQL), name="company_bank_swift_chk"),
            models.CheckConstraint(condition=_in("purpose", BankPurpose), name="company_bank_purpose_chk"),
            models.CheckConstraint(
                condition=(Q(account_no_enc__isnull=True) & Q(account_no_masked=""))
                | (Q(account_no_enc__isnull=False) & ~Q(account_no_masked="")),
                name="company_bank_account_chk",
            ),
            models.CheckConstraint(
                condition=(Q(iban_enc__isnull=True) & Q(iban_masked=""))
                | (Q(iban_enc__isnull=False) & ~Q(iban_masked="")),
                name="company_bank_iban_chk",
            ),
            models.CheckConstraint(
                condition=Q(verified_by__isnull=True, verified_at__isnull=True)
                | Q(verified_by__isnull=False, verified_at__isnull=False),
                name="company_bank_verified_chk",
            ),
            models.CheckConstraint(
                condition=Q(verified_by__isnull=True) | ~Q(verified_by=F("details_changed_by")),
                name="company_bank_second_person_chk",
            ),
            models.CheckConstraint(
                condition=Q(verified_by__isnull=True) | ~Q(account_no_masked="", iban_masked=""),
                name="company_bank_verified_number_chk",
            ),
            models.CheckConstraint(
                condition=Q(is_default_collection=False)
                | (Q(is_active=True) & ~Q(purpose=BankPurpose.PAYMENT.value)),
                name="company_bank_default_chk",
            ),
            models.UniqueConstraint(
                fields=["company", "currency"],
                condition=Q(is_default_collection=True),
                name="company_bank_default_uq",
                nulls_distinct=False,
            ),
        ]

    def __str__(self) -> str:
        return f"{self.swift_code} {self.account_no_masked or self.iban_masked or 'without number'}"
