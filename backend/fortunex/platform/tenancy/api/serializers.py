from rest_framework import serializers

from fortunex.platform.tenancy.models import BusinessHoliday, Company, Location


class CompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = [
            "id",
            "code",
            "legal_name",
            "short_name",
            "doc_prefix",
            "country_code",
            "functional_currency",
            "fiscal_year_start_month",
            "timezone",
            "is_active",
        ]
        read_only_fields = fields


class LocationSerializer(serializers.ModelSerializer):
    company_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = Location
        fields = [
            "id",
            "company_id",
            "code",
            "name",
            "location_type",
            "country_code",
            "timezone",
            "is_active",
        ]
        read_only_fields = fields


class BusinessHolidaySerializer(serializers.ModelSerializer):
    location_id = serializers.UUIDField(required=False, allow_null=True)

    class Meta:
        model = BusinessHoliday
        fields = ["id", "location_id", "holiday_date", "name"]
        read_only_fields = ["id"]
        validators: list = []  # uniqueness (incl. NULL location) is reported by the view

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Give the holiday a name.")
        return value
