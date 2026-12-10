from rest_framework import serializers

from fortunex.platform.tenancy.models import Company, Location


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
