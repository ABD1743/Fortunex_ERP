"""Master data API shapes. Field formats are checked here; business rules in ``services``."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from rest_framework import serializers

from fortunex.modules.masters.domain.rules import (
    MAX_CAPACITY,
    MAX_LEAD_TIME_DAYS,
    MAX_YEAR,
    MIN_YEAR,
    PartyRole,
    RateType,
)
from fortunex.modules.masters.models import (
    ADDRESS_TYPE_CHOICES,
    CAPABILITY_CHOICES,
    CERTIFICATION_CHOICES,
    MANUAL_STATUS_CHOICES,
    MATERIAL_CHOICES,
    RATE_TYPE_CHOICES,
    ROLE_CHOICES,
    SCOPE_CHOICES,
    SEASON_TYPE_CHOICES,
    Country,
    Currency,
    ExchangeRate,
    FactoryCertification,
    FactoryProfile,
    Party,
    PartyAddress,
    PartyContact,
    Season,
    SupplierProfile,
)


def _values(enum: type[StrEnum]) -> list[str]:
    return [m.value for m in enum]


# --- reference data --------------------------------------------------------------------------------
class CountrySerializer(serializers.ModelSerializer):
    class Meta:
        model = Country
        fields = ("code", "name")


class CurrencySerializer(serializers.ModelSerializer):
    class Meta:
        model = Currency
        fields = ("code", "name", "symbol", "minor_units", "is_active", "row_version")


class CurrencyUpdateSerializer(serializers.Serializer):
    row_version = serializers.IntegerField(min_value=1)
    name = serializers.CharField(max_length=60, required=False)
    symbol = serializers.CharField(max_length=8, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)


class ExchangeRateSerializer(serializers.ModelSerializer):
    from_currency = serializers.CharField(source="from_currency_id")
    to_currency = serializers.CharField(source="to_currency_id")

    class Meta:
        model = ExchangeRate
        fields = (
            "id",
            "from_currency",
            "to_currency",
            "rate_date",
            "rate_type",
            "rate",
            "source",
            "created_at",
        )


class ExchangeRateCreateSerializer(serializers.Serializer):
    from_currency = serializers.RegexField(r"^[A-Za-z]{3}$")
    to_currency = serializers.RegexField(r"^[A-Za-z]{3}$")
    rate_date = serializers.DateField()
    rate_type = serializers.ChoiceField(choices=RATE_TYPE_CHOICES, default=RateType.SPOT.value)
    rate = serializers.DecimalField(max_digits=20, decimal_places=8, min_value=0)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Declared here: a class attribute named ``source`` clashes with Field.source.
        self.fields["source"] = serializers.CharField(
            max_length=60, required=False, allow_blank=True, default=""
        )


# --- parties ---------------------------------------------------------------------------------------
class PartyListSerializer(serializers.ModelSerializer):
    roles = serializers.SerializerMethodField()
    country_code = serializers.CharField(source="country_id")
    country_name = serializers.CharField(source="country.name")

    class Meta:
        model = Party
        fields = (
            "id",
            "code",
            "name",
            "short_name",
            "country_code",
            "country_name",
            "roles",
            "status",
            "is_related_party",
            "ai_generated",
            "updated_at",
        )

    def get_roles(self, party: Party) -> list[str]:
        return sorted(r.role for r in party.roles.all())


class PartyRefSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    code = serializers.CharField()
    name = serializers.CharField()
    status = serializers.CharField()


class AddressSerializer(serializers.ModelSerializer):
    country_code = serializers.CharField(source="country_id")

    class Meta:
        model = PartyAddress
        fields = (
            "id",
            "address_type",
            "label",
            "line1",
            "line2",
            "city",
            "state",
            "postal_code",
            "country_code",
            "is_default",
            "row_version",
        )


class ContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = PartyContact
        fields = (
            "id",
            "name",
            "job_title",
            "email",
            "phone",
            "receives_documents",
            "is_primary",
            "row_version",
        )


class CertificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = FactoryCertification
        fields = (
            "id",
            "cert_type",
            "certificate_no",
            "issued_by",
            "valid_from",
            "valid_until",
            "row_version",
        )


class FactoryProfileSerializer(serializers.ModelSerializer):
    capabilities = serializers.ListField(child=serializers.CharField())

    class Meta:
        model = FactoryProfile
        fields = (
            "capabilities",
            "monthly_capacity_pcs",
            "sewing_lines",
            "employee_count",
            "notes",
            "row_version",
        )


class SupplierProfileSerializer(serializers.ModelSerializer):
    material_categories = serializers.ListField(child=serializers.CharField())

    class Meta:
        model = SupplierProfile
        fields = ("material_categories", "lead_time_days", "minimum_order", "notes", "row_version")


class PartyCompanySerializer(serializers.Serializer):
    id = serializers.UUIDField(source="company_id")
    code = serializers.CharField(source="company.code")
    name = serializers.CharField(source="company.legal_name")


class PartyDetailSerializer(serializers.ModelSerializer):
    roles = serializers.SerializerMethodField()
    country_code = serializers.CharField(source="country_id")
    country_name = serializers.CharField(source="country.name")
    default_currency = serializers.CharField(source="default_currency_id", allow_null=True)
    parent_party = PartyRefSerializer(allow_null=True)
    merged_into = PartyRefSerializer(allow_null=True)
    companies = PartyCompanySerializer(many=True)
    addresses = AddressSerializer(many=True)
    contacts = ContactSerializer(many=True)
    certifications = CertificationSerializer(many=True)
    factory_profile = serializers.SerializerMethodField()
    supplier_profile = serializers.SerializerMethodField()
    brands = serializers.SerializerMethodField()
    approved_by_name = serializers.SerializerMethodField()
    tax_ids = serializers.DictField(child=serializers.CharField())

    class Meta:
        model = Party
        fields = (
            "id",
            "code",
            "name",
            "short_name",
            "roles",
            "business_scope",
            "country_code",
            "country_name",
            "tax_ids",
            "default_currency",
            "parent_party",
            "is_related_party",
            "website",
            "notes",
            "status",
            "status_reason",
            "merged_into",
            "approved_by_name",
            "approved_at",
            "ai_generated",
            "ai_confidence",
            "ai_reviewed_at",
            "companies",
            "addresses",
            "contacts",
            "certifications",
            "factory_profile",
            "supplier_profile",
            "brands",
            "created_at",
            "updated_at",
            "row_version",
        )

    def get_roles(self, party: Party) -> list[str]:
        return sorted(r.role for r in party.roles.all())

    def get_approved_by_name(self, party: Party) -> str | None:
        user = party.approved_by
        return (user.display_name or user.email) if user else None

    @staticmethod
    def _related(party: Party, name: str) -> Any:
        try:
            return getattr(party, name)
        except (FactoryProfile.DoesNotExist, SupplierProfile.DoesNotExist):
            return None

    def get_factory_profile(self, party: Party) -> dict[str, Any] | None:
        profile = self._related(party, "factory_profile")
        return dict(FactoryProfileSerializer(profile).data) if profile else None

    def get_supplier_profile(self, party: Party) -> dict[str, Any] | None:
        profile = self._related(party, "supplier_profile")
        return dict(SupplierProfileSerializer(profile).data) if profile else None

    def get_brands(self, party: Party) -> list[dict[str, Any]]:
        rows = party.children.filter(roles__role=PartyRole.BRAND).order_by("code")
        return [{"id": str(p.pk), "code": p.code, "name": p.name, "status": p.status} for p in rows]


class _PartyFields(serializers.Serializer):
    code = serializers.CharField(max_length=8)
    name = serializers.CharField(max_length=200)
    roles = serializers.ListField(
        child=serializers.ChoiceField(choices=ROLE_CHOICES), min_length=1, max_length=14
    )
    country_code = serializers.RegexField(r"^[A-Za-z]{2}$")
    short_name = serializers.CharField(max_length=60, required=False, allow_blank=True)
    business_scope = serializers.ChoiceField(choices=SCOPE_CHOICES, required=False)
    tax_ids = serializers.DictField(
        child=serializers.CharField(max_length=40, allow_blank=True), required=False
    )
    default_currency = serializers.RegexField(r"^[A-Za-z]{3}$", required=False, allow_null=True)
    parent_party_id = serializers.UUIDField(required=False, allow_null=True)
    is_related_party = serializers.BooleanField(required=False)
    website = serializers.CharField(max_length=200, required=False, allow_blank=True)
    notes = serializers.CharField(max_length=1000, required=False, allow_blank=True)
    company_ids = serializers.ListField(child=serializers.UUIDField(), required=False, max_length=50)
    confirm_not_duplicate = serializers.BooleanField(required=False, default=False)


class PartyCreateSerializer(_PartyFields):
    pass


class PartyUpdateSerializer(_PartyFields):
    row_version = serializers.IntegerField(min_value=1)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        for name, f in self.fields.items():
            if name not in ("row_version", "confirm_not_duplicate"):
                f.required = False


class SimilarPartySerializer(serializers.Serializer):
    id = serializers.UUIDField(source="party.id")
    code = serializers.CharField(source="party.code")
    name = serializers.CharField(source="party.name")
    status = serializers.CharField(source="party.status")
    reason = serializers.CharField()
    score = serializers.FloatField()


class PartyRowVersionSerializer(serializers.Serializer):
    row_version = serializers.IntegerField(min_value=1)


class StatusChangeSerializer(PartyRowVersionSerializer):
    status = serializers.ChoiceField(choices=MANUAL_STATUS_CHOICES)
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class MergeSerializer(PartyRowVersionSerializer):
    into_party_id = serializers.UUIDField()
    reason = serializers.CharField(max_length=300)


class AddressInputSerializer(serializers.Serializer):
    address_type = serializers.ChoiceField(choices=ADDRESS_TYPE_CHOICES)
    line1 = serializers.CharField(max_length=200)
    line2 = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    city = serializers.CharField(max_length=100)
    state = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    postal_code = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")
    country_code = serializers.RegexField(r"^[A-Za-z]{2}$")
    is_default = serializers.BooleanField(required=False, default=False)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Declared here: a class attribute named ``label`` clashes with Field.label.
        self.fields["label"] = serializers.CharField(
            max_length=60, required=False, allow_blank=True, default=""
        )


class AddressUpdateSerializer(AddressInputSerializer):
    row_version = serializers.IntegerField(min_value=1)


class ContactInputSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    job_title = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    email = serializers.CharField(max_length=254, required=False, allow_blank=True, default="")
    phone = serializers.CharField(max_length=30, required=False, allow_blank=True, default="")
    receives_documents = serializers.BooleanField(required=False, default=False)
    is_primary = serializers.BooleanField(required=False, default=False)


class ContactUpdateSerializer(ContactInputSerializer):
    row_version = serializers.IntegerField(min_value=1)


class CertificationInputSerializer(serializers.Serializer):
    cert_type = serializers.ChoiceField(choices=CERTIFICATION_CHOICES)
    certificate_no = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    issued_by = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    valid_from = serializers.DateField(required=False, allow_null=True, default=None)
    valid_until = serializers.DateField(required=False, allow_null=True, default=None)


class CertificationUpdateSerializer(CertificationInputSerializer):
    row_version = serializers.IntegerField(min_value=1)


class FactoryProfileInputSerializer(serializers.Serializer):
    capabilities = serializers.ListField(
        child=serializers.ChoiceField(choices=CAPABILITY_CHOICES),
        required=False,
        default=list,
        max_length=20,
    )
    monthly_capacity_pcs = serializers.IntegerField(
        min_value=1, max_value=MAX_CAPACITY, required=False, allow_null=True, default=None
    )
    sewing_lines = serializers.IntegerField(
        min_value=0, max_value=5000, required=False, allow_null=True, default=None
    )
    employee_count = serializers.IntegerField(
        min_value=0, max_value=1_000_000, required=False, allow_null=True, default=None
    )
    notes = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")


class SupplierProfileInputSerializer(serializers.Serializer):
    material_categories = serializers.ListField(
        child=serializers.ChoiceField(choices=MATERIAL_CHOICES),
        required=False,
        default=list,
        max_length=20,
    )
    lead_time_days = serializers.IntegerField(
        min_value=0, max_value=MAX_LEAD_TIME_DAYS, required=False, allow_null=True, default=None
    )
    minimum_order = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    notes = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")


# --- seasons ---------------------------------------------------------------------------------------
class SeasonSerializer(serializers.ModelSerializer):
    buyer = PartyRefSerializer(allow_null=True)

    class Meta:
        model = Season
        fields = (
            "id",
            "code",
            "name",
            "season_type",
            "year",
            "buyer",
            "start_date",
            "end_date",
            "sequence",
            "is_active",
            "row_version",
        )


class SeasonInputSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=20)
    name = serializers.CharField(max_length=100)
    season_type = serializers.ChoiceField(choices=SEASON_TYPE_CHOICES)
    year = serializers.IntegerField(min_value=MIN_YEAR, max_value=MAX_YEAR)
    buyer_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    start_date = serializers.DateField(required=False, allow_null=True, default=None)
    end_date = serializers.DateField(required=False, allow_null=True, default=None)
    sequence = serializers.IntegerField(min_value=0, max_value=999, required=False, default=0)
    is_active = serializers.BooleanField(required=False, default=True)


class SeasonUpdateSerializer(SeasonInputSerializer):
    row_version = serializers.IntegerField(min_value=1)
